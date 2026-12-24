"""Keep inventory reads bounded without depending on wall-clock timings."""

import unittest
from unittest.mock import patch

from core import adapters
from engine import Engine


class InventoryReadTests(unittest.TestCase):
    def setUp(self):
        self.app = Engine(":memory:")
        self.addCleanup(self.app.close)
        self.db = self.app.db
        self.ids = self.db.save(
            1,
            [
                dict(
                    name=f"测试 {i}",
                    ip=f"192.0.2.{i}",
                    https=i != 1,
                    port=80 if i == 1 else 443,
                    model="DH-IPC-HFW1230S" if i == 3 else "CQ01",
                )
                for i in range(1, 8)
            ],
        )
        self.sql = []
        self.db._db.set_trace_callback(self.sql.append)

    def reads(self, table):
        return [
            q
            for q in map(lambda s: " ".join(s.lower().split()), self.sql)
            if q.startswith("select ") and f" from {table} " in q
        ]

    def test_one_inventory_read_per_request_including_plan_and_acceptance(self):
        ids = self.ids[4:1:-1]
        for action, payload in (
            ("state", dict(project=1)),
            ("plan", dict(ids=ids, start="192.0.2.1", prefix=24)),
            ("acceptance", dict(ids=ids, project=1, demo=False, baseline="none")),
        ):
            with self.subTest(action=action):
                self.sql.clear()
                result = self.app.handle(action, payload)
                self.assertEqual(len(self.reads("devices")), 1)
                if action == "plan":
                    self.assertEqual([r["id"] for r in result], ids)
                    self.assertEqual(result[0]["conflict"], "测试 1")
                if action == "acceptance":
                    self.assertEqual([r["id"] for r in result["rows"]], ids)
                    self.assertEqual(result["rows"][-1]["brand"], "大华")

    def test_small_selection_and_check_update_only_load_requested_devices(self):
        ids = self.ids[5:2:-1]
        selected = self.app._selection(ids)
        self.assertEqual([r["id"] for r in selected], ids)
        self.db.record(1, [dict(id=k, status="offline") for k in ids])
        queries = self.reads("devices")
        self.assertEqual(len(queries), 2)
        for query in queries:
            self.assertIn("id in (", query)
            self.assertIn("project =", query)
        self.assertEqual([r["id"] for r in self.db.history(1)[0]["results"]], ids)

    def test_selection_rechecks_project_and_current_rows(self):
        key = self.ids[0]
        other = self.db.create_project("另一个项目")
        (foreign,) = self.db.save(other, [dict(name="其他", ip="192.0.2.1")])
        for ids in ([True], [key, key], [str(key)], [2**63], [key, foreign], []):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.app._selection(ids)
        self.assertEqual(self.app._selection([key])[0]["port"], 80)
        self.db.save(1, [dict(id=key, port=81)])
        self.assertEqual(self.app._selection([key])[0]["port"], 81)
        self.db.remove(1, [key])
        with self.assertRaises(ValueError):
            self.app._selection([key])
        with self.assertRaises(ValueError):
            self.app.handle("state", dict(project=999))
        self.assertEqual(self.app.project, 1)

    def test_large_selection_and_legacy_record_ids_keep_order_and_atomicity(self):
        ids = self.db.save(
            1,
            [dict(name=f"测试 {i}", ip=f"192.0.2.{i}") for i in range(8, 111)],
        )[::-1]
        self.assertEqual([d["id"] for d in self.app._selection(ids)], ids)
        self.db.record(1, [dict(id=str(k), status="online") for k in ids])
        latest = self.db.history(1)[0]
        self.assertEqual([r["id"] for r in latest["results"]], ids)
        first = dict(id=ids[0], status="offline")
        with self.assertRaisesRegex(ValueError, "第 2 行"):
            self.db.record(1, [first, dict(first, id=str(ids[0]))])
        self.assertEqual(self.db.history(1), [latest])
        self.assertEqual(self.app._selection(ids[:1])[0]["status"], "online")

    def test_snapshot_skips_non_candidates_without_changing_brand_analysis(self):
        brands = ("dahua", "uniview", "hikvision", None, "generic")
        self.db.record(
            1,
            [
                dict(id=k, status="online", manufacturer=b)
                for k, b in zip(self.ids, brands)
            ],
        )
        with patch("engine.adapters.identify", wraps=adapters.identify) as identify:
            rows = self.app.snapshot()["devices"]
        self.assertEqual(
            [r.get("adapter") for r in rows],
            [None, "uniview", None, None, None, None, None],
        )
        self.assertEqual(identify.call_count, 2)
        context = dict(project=1, demo=False)
        full = self.app.handle("adapters", context)["rows"]
        self.assertEqual(
            [r["source"] for r in full[:3]], ["reported", "reported", "conflict"]
        )
        after = self.app.handle(
            "setAdapter", dict(context, key="uniview", enabled=False)
        )
        self.assertEqual(after["snapshot"], self.app.snapshot())
        self.assertTrue(all("adapter" not in r for r in after["snapshot"]["devices"]))

    def test_http_only_and_demo_state_skip_history_and_identification(self):
        self.db.record(1, [dict(id=self.ids[0], status="online", manufacturer="dahua")])
        with patch("engine.adapters.identify", wraps=adapters.identify) as identify:
            self.sql.clear()
            self.app.snapshot()
            self.assertFalse(self.reads("tasks"))
            self.app.handle("demo", dict(enabled=True))
            identify.assert_not_called()

    def test_partial_report_keeps_full_inventory_for_export_validation(self):
        self.db.record(
            1,
            [
                dict(id=self.ids[0], status="online", manufacturer="dahua"),
                dict(id=self.ids[1], status="online", manufacturer="uniview"),
            ],
        )
        payload = dict(project=1, demo=False, ids=self.ids[:1], baseline="none")
        with patch("engine.adapters.identify", wraps=adapters.identify) as identify:
            report = self.app.handle("acceptance", payload)
        self.assertEqual(identify.call_count, 2)
        self.assertEqual(report["rows"][0]["brand"], "大华")
        self.assertEqual(self.app.acceptance.inventory, self.app.snapshot()["devices"])
        self.assertEqual(self.app.acceptance.inventory[1]["adapter"], "uniview")

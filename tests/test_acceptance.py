"""Offline acceptance review always uses the caller's inventory, never baseline status."""

import csv
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from core import reports
from engine import Engine


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.app = Engine(":memory:", True)
        self.addCleanup(self.app.close)
        self.snap = self.app.snapshot()
        self.rows = self.snap["devices"]
        self.ids = [r["id"] for r in self.rows]
        self.project = self.snap["project"]
        self.name = next(
            p["name"] for p in self.snap["projects"] if p["id"] == self.project
        )
        self.query = dict(
            project=self.project, demo=True, ids=self.ids, baseline="none"
        )
        self.enterContext(
            patch(
                "socket.socket",
                side_effect=AssertionError("offline review must not connect"),
            )
        )

    def file(self, ext=".xlsx"):
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
            path = Path(f.name)
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def inspect(self, **changes):
        return self.app.handle("acceptance", self.query | changes)

    def compare(self, rows, ext=".xlsx", ids=None):
        path = self.file(ext)
        reports.write_rows(path, rows, self.name, True)
        return self.inspect(path=str(path), baseline="file", ids=ids or self.ids)

    def export(self, report, path, **changes):
        payload = dict(
            project=self.project, demo=True, token=report["token"], path=str(path)
        )
        return self.app.handle("acceptanceExport", payload | changes)

    def test_offline_whole_project_keeps_order_and_last_checks(self):
        before = self.app.handle("history", {})
        r = self.inspect(ids=self.ids[::-1])
        self.assertEqual([d["id"] for d in r["rows"]], self.ids[::-1])
        self.assertEqual(r["projectName"], self.name)
        self.assertRegex(r["token"], "^[0-9a-f]{32}$")
        self.assertTrue(r["whole"])
        self.assertEqual(set(d["health"] for d in r["rows"]), {"ok", "review", "issue"})
        self.assertTrue(all(d["comparison"] == "none" for d in r["rows"]))
        self.assertEqual(r["differences"] + r["missing"], [])
        self.assertEqual(self.app.snapshot(), self.snap)
        self.assertEqual(self.app.handle("history", {}), before)

    def test_stale_unknown_invalid_and_future_times_do_not_pass(self):
        from core.acceptance import assess

        now = datetime(2026, 12, 24, 14, 0, 0)
        for age, expected in [
            (0, "ok"),
            (86400, "ok"),
            (86401, "review"),
            (-1, "review"),
            (None, "review"),
        ]:
            checked = (
                (now - timedelta(seconds=age)).strftime("%Y-%m-%d %H:%M:%S")
                if age is not None
                else "bad"
            )
            result = assess(dict(self.rows[0], checked=checked), now, False)
            self.assertEqual(result["health"], expected)
            if expected == "review":
                self.assertTrue(result["reasons"] and result["advice"])
        for status, expected in [
            ("unknown", "review"),
            ("offline", "issue"),
            ("error", "issue"),
        ]:
            result = assess(
                dict(self.rows[0], checked="", status=status, firmware="", serial=""),
                now,
                False,
            )
            self.assertEqual(result["health"], expected)
            self.assertTrue(result["advice"])

    def test_selection_uses_project_wide_duplicate_serial_index(self):
        self.app.handle(
            "save", dict(rows=[dict(id=self.ids[1], serial=self.rows[0]["serial"])])
        )
        r = self.compare(self.rows, ids=self.ids[:1])
        self.assertFalse(r["whole"])
        self.assertEqual(r["missing"], [])
        self.assertEqual(r["rows"][0]["comparison"], "ambiguous")
        self.assertEqual(r["rows"][0]["health"], "review")
        self.assertIn("序列号", "".join(r["rows"][0]["reasons"]))

    def test_serial_follows_moved_device_and_ignores_baseline_health(self):
        for ext in (".csv", ".xlsx"):
            old = dict(
                self.rows[0],
                ip="192.0.2.200",
                name="=旧名称",
                port=443,
                https=True,
                group="历史区域",
                model="旧型号",
                firmware="旧固件",
                status="offline",
                detail="不应进入报告",
            )
            r = self.compare([old], ext, ids=self.ids[:1])
            self.assertEqual(r["rows"][0]["health"], "ok")
            self.assertEqual(r["rows"][0]["comparison"], "changed")
            self.assertNotIn("不应进入报告", json.dumps(r, ensure_ascii=False))
            self.assertEqual(len(r["differences"]), 7)
            fields = {d["field"]: (d["before"], d["after"]) for d in r["differences"]}
            self.assertEqual(fields["IP地址"], ("192.0.2.200", self.rows[0]["ip"]))
            self.assertEqual(fields["HTTPS"], ("是", "否"))
            self.assertEqual(fields["设备名称"][0], "=旧名称")

    def test_ip_fallback_respects_serial_identity_and_baseline_only_scope(self):
        old = [
            dict(self.rows[0], serial=""),
            dict(self.rows[1], serial="NEW"),
            self.rows[2],
            dict(self.rows[3], serial="extra", ip="192.0.2.210"),
        ]
        r = self.compare(old)
        self.assertEqual(
            [x["comparison"] for x in r["rows"][:4]],
            ["changed", "ambiguous", "same", "unmatched"],
        )
        self.assertEqual([x["ip"] for x in r["missing"]], ["192.0.2.210"])
        partial = self.compare(old, ids=self.ids[:3])
        self.assertEqual(partial["missing"], [])

    def test_reused_ip_does_not_hide_a_missing_baseline_device(self):
        old = [
            dict(self.rows[0], ip="192.0.2.210"),
            dict(self.rows[0], serial="gone", name="旧设备"),
        ]
        report = self.compare(old)
        self.assertEqual(report["rows"][0]["comparison"], "changed")
        self.assertEqual(
            report["missing"], [dict(name="旧设备", ip=self.rows[0]["ip"])]
        )

    def test_no_double_match_when_device_moves_to_vacated_address(self):
        old = [dict(self.rows[0], ip=self.rows[1]["ip"])]
        self.app.handle("save", dict(rows=[dict(id=self.ids[1], serial="")]))
        r = self.compare(old, ids=self.ids[:2])
        self.assertEqual([x["comparison"] for x in r["rows"]], ["changed", "ambiguous"])
        self.assertEqual(len(r["differences"]), 1)

    def test_invalid_baselines_fail_without_modifying_inventory(self):
        path = self.file(".csv")
        for name, demo in [(self.name, False), ("wrong", True)]:
            reports.write_rows(path, self.rows[:1], name, demo)
            with self.assertRaises(ValueError):
                self.inspect(path=str(path), baseline="file")
        with self.assertRaises(ValueError):
            self.compare(self.rows[:1] * 2)
        for data in [
            [["name", "ip"], ["设备", "192.0.2.10"]],
            [
                list(reports.EDITABLE),
                ["设备", "192.0.2.10", "", "", "是", "型号", "S", "V1"],
            ],
            [
                list(reports.EDITABLE),
                ["设备", "192.0.2.10", "", 443, "", "型号", "S", "V1"],
            ],
            [
                list(reports.EDITABLE),
                ["=1+1", "192.0.2.10", "", 443, "是", "型号", "S", "V1"],
            ],
        ]:
            with path.open("w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows(data)
            with self.assertRaises(ValueError):
                self.inspect(path=str(path), baseline="file")
        self.assertEqual(self.app.snapshot(), self.snap)

    def test_demo_baseline_only_in_demo_and_never_changes_inventory(self):
        r = self.inspect(baseline="demo")
        self.assertTrue(r["differences"])
        self.assertEqual(self.app.snapshot(), self.snap)
        self.app.handle("demo", dict(enabled=False))
        snap = self.app.handle("save", dict(rows=[dict(name="设备", ip="192.0.2.20")]))
        with self.assertRaises(ValueError):
            self.inspect(
                project=snap["project"],
                demo=False,
                ids=[snap["devices"][0]["id"]],
                baseline="demo",
            )
        with self.assertRaises(ValueError):
            self.export(r, self.file())

    def test_invalid_requests_or_stale_exports_refused(self):
        for fields in [
            dict(ids=[]),
            dict(ids=[True]),
            dict(ids=self.ids[:1] * 2),
            dict(ids=[500]),
            dict(project=True),
            dict(demo=1),
            dict(baseline="other"),
            dict(path="x"),
            dict(baseline="file"),
        ]:
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.inspect(**fields)
        path = self.file()
        first = self.inspect()
        second = self.inspect(ids=self.ids[:3])
        for report, args in [
            (first, {}),
            (second, dict(token="a" * 32)),
            (second, dict(rows=[])),
            (second, dict(project=True)),
        ]:
            with self.assertRaises(ValueError):
                self.export(report, path, **args)
        self.app.handle("save", dict(rows=[dict(id=self.ids[0], name="changed")]))
        with self.assertRaises(ValueError):
            self.export(second, path)
        self.assertEqual(path.stat().st_size, 0)

    def test_compare_does_not_overwrite_the_source_workbook(self):
        path = self.file()
        reports.write_rows(path, self.rows[:3], self.name, True)
        before = path.read_bytes()
        r = self.inspect(path=str(path), baseline="file")
        self.assertNotIn(str(path), str(r))
        with self.assertRaises(ValueError):
            self.export(r, path)
        self.assertEqual(path.read_bytes(), before)

    def test_export_exact_review_only_and_no_path_in_reply(self):
        from openpyxl import load_workbook

        path = self.file()
        report = self.inspect(baseline="demo", ids=self.ids[:3])
        self.assertEqual(self.export(report, path), 3)
        book = load_workbook(path)
        self.addCleanup(book.close)
        self.assertEqual(book.sheetnames, ["验收概览", "健康明细", "配置差异"])
        values = str([list(ws.values) for ws in book])
        self.assertIn(self.rows[0]["ip"], values)
        self.assertNotIn(self.rows[3]["serial"], values)
        self.assertNotIn(report["token"], values)
        self.assertNotIn(str(path), values)

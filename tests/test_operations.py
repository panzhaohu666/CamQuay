"""Trusted inventory operations. Use documentation addresses and no network."""

import unittest
from unittest.mock import patch
from engine import Engine


class OperationTests(unittest.TestCase):
    def setUp(self):
        self.app = Engine(":memory:", True)
        self.addCleanup(self.app.close)
        snap = self.app.snapshot()
        self.ctx = dict(project=snap["project"], demo=True, confirmed=True)
        self.target = {k: snap["devices"][0][k] for k in ("id", "ip", "port", "https")}

    def test_discovery_demo_isolated_per_interface_and_no_mutation(self):
        before = self.app.snapshot()
        with patch("socket.socket", side_effect=AssertionError):
            for ip, mode in [("192.0.2.1", "probe"), ("198.51.100.1", "hello")]:
                found = self.app.handle(
                    "discover", dict(self.ctx, mode=mode, ip=ip, prefix=24)
                )
                self.assertEqual(len(found), 3)
                self.assertTrue(all(d["ip"].startswith(ip[:-1]) for d in found))
                self.assertTrue(any(d["https"] for d in found))
        self.assertEqual(self.app.snapshot(), before)

    def test_demo_discovery_ranges_overlap_and_keep_context_checks(self):
        request = dict(self.ctx, mode="probe", ip="198.51.100.1", prefix=24)
        ranges = [
            dict(start="198.51.100.0", end="198.51.100.11"),
            dict(start="198.51.100.11", end="198.51.100.12"),
            dict(start="198.51.100.151", end="198.51.100.255"),
        ]
        with patch("socket.socket", side_effect=AssertionError):
            rows = self.app.handle("discover", dict(request, ranges=ranges))
            self.assertEqual(
                [r["ip"] for r in rows], ["198.51.100.11", "198.51.100.151"]
            )
            for invalid in [None, {}, [], [dict(start="192.0.2.3", end="192.0.2.4")]]:
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    self.app.handle("discover", dict(request, ranges=invalid))
            with self.assertRaises(ValueError):
                self.app.handle(
                    "discover", dict(request, ranges=ranges, confirmed=False)
                )

    def test_reject_stale_project_and_unconfirmed_operations(self):
        cases = [
            ("discover", {"ip": "192.0.2.1", "prefix": 24, "mode": "probe"}),
            ("regroup", {"source": "园区周界", "destination": "南区", "count": 20}),
            ("refresh", {"targets": [self.target]}),
        ]
        with patch("socket.socket", side_effect=AssertionError):
            for action, body in cases:
                for bad in [
                    dict(confirmed=1),
                    dict(demo=False),
                    dict(project=99),
                    dict(username="x"),
                ]:
                    with (
                        self.subTest(action=action, bad=bad),
                        self.assertRaises(ValueError),
                    ):
                        self.app.handle(action, {**self.ctx, **body, **bad})

    def test_refresh_only_confirmed_targets_and_history(self):
        with patch("core.onvif.read_device", side_effect=AssertionError):
            progress = []
            before = self.app.snapshot()["devices"]
            req = dict(self.ctx, targets=[self.target])
            first = self.app.handle("refresh", req, progress.append)["devices"]
            self.assertNotEqual(first[0]["status"], before[0]["status"])
            self.assertEqual(first[1:], before[1:])
            self.assertEqual(progress[0]["total"], 1)
            second = self.app.handle("refresh", req)["devices"]
            self.assertNotEqual(second[0]["status"], first[0]["status"])
            self.assertEqual(len(self.app.handle("history", {})[0]["results"]), 1)

    def test_refresh_fails_closed_before_network(self):
        self.app.handle("demo", {"enabled": False})
        self.app.handle(
            "save", dict(rows=[dict(ip=self.target["ip"], name="虚拟设备")])
        )
        ctx = dict(self.ctx, demo=False, project=1)
        with patch("core.onvif.read_device", side_effect=AssertionError):
            for changes in [
                dict(ip="192.0.2.98"),
                dict(id=True),
                dict(https=0),
                dict(port=8081),
                dict(password="none"),
            ]:
                with self.assertRaises(ValueError):
                    self.app.handle(
                        "refresh", dict(ctx, targets=[dict(self.target, **changes)])
                    )
            for invalid in [[], [self.target] * 2, [self.target] * 101, [{}]]:
                with self.assertRaises(ValueError):
                    self.app.handle("refresh", dict(ctx, targets=invalid))
        self.assertEqual(self.app.handle("history", {}), [])

    def test_refresh_no_credentials_and_persists(self):
        self.app.handle("demo", {"enabled": False})
        self.app.handle(
            "save", dict(rows=[dict(ip=self.target["ip"], name="虚拟设备")])
        )

        def read(row):
            self.assertEqual(row["ip"], self.target["ip"])
            return dict(id=row["id"], status="online", detail="已读取", model="CQ-X")

        with patch("core.onvif.read_device", read):
            snap = self.app.handle(
                "refresh", dict(self.ctx, demo=False, project=1, targets=[self.target])
            )
        self.assertEqual(snap["devices"][0]["model"], "CQ-X")
        self.assertIn("定时", self.app.handle("history", {})[0]["results"][0]["detail"])

    def test_regroup_rename_merge_and_ungroup_preserve_devices(self):
        def regroup(src, dst, n):
            return self.app.handle(
                "regroup", dict(self.ctx, source=src, destination=dst, count=n)
            )["devices"]

        before = self.app.snapshot()["devices"]
        renamed = regroup("园区周界", "东院", 20)
        self.assertEqual(renamed[0], dict(before[0], group="东院"))
        self.assertEqual(renamed[1], before[1])
        merged = regroup("东院", "办公楼", 20)
        self.assertEqual(sum(d["group"] == "办公楼" for d in merged), 40)
        with self.assertRaises(ValueError):
            regroup("办公楼", "", 20)
        self.assertEqual(self.app.snapshot()["devices"], merged)
        free = regroup("办公楼", "", 40)
        self.assertEqual(sum(not d["group"] for d in free), 40)
        self.assertEqual(len(regroup("", "新区", 40)), 100)
        with self.assertRaises(ValueError):
            regroup("新区", "新区", 40)

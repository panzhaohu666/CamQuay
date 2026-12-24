"""Engine integration with synthetic projects only."""

import tempfile
import unittest
from uuid import uuid4
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from engine import Engine


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch("socket.socket", side_effect=AssertionError("unexpected network"))
        )
        self.root = Path(tempfile.gettempdir()) / f"delivery-{uuid4().hex}"
        self.root.mkdir()
        self.addCleanup(self.root.rmdir)
        for name in ["original.sqlite3", "副本.sqlite3", "估算表.xlsx", "copy.sqlite3"]:
            self.addCleanup((self.root / name).unlink, missing_ok=True)
        self.db = self.root / "original.sqlite3"
        self.app = Engine(self.db)
        self.addCleanup(self.app.close)
        self.ctx = dict(project=1, demo=False)
        self.rows = [
            dict(ip="192.0.2.1", name="private-one", group="A", serial="PRIVATE-123"),
            dict(ip="192.0.2.2", name="private-two", group="A"),
            dict(ip="192.0.2.3", name="private-three"),
        ]
        self.snap = self.app.handle("save", dict(rows=self.rows))
        self.params = dict(
            **self.ctx,
            ids=[1, 2],
            days=30,
            margin=10,
            diskTB=1,
            groups=[dict(group="A", count=2, channels=1, kbps=4096, hours=24)],
        )
        self.file = self.root / "估算表.xlsx"

    def estimate(self):
        return self.app.handle("storage", self.params)

    def test_preview_matches_export_and_keeps_inventory_private(self):
        report = self.estimate()
        self.assertEqual(report["count"], 2)
        self.assertEqual(report["disks"], 3)
        self.assertFalse(report["whole"])
        self.assertEqual(report["projectName"], "默认项目")
        self.assertAlmostEqual(report["requiredTB"], 2.9196288)
        self.assertRegex(report["token"], r"^[a-f0-9]{32}$")
        payload = dict(**self.ctx, token=report["token"], path=str(self.file))
        self.assertEqual(self.app.handle("storageExport", payload), 2)
        wb = load_workbook(self.file)
        try:
            self.assertEqual(wb.sheetnames, ["容量概览", "分组明细"])
            text = str([list(sheet.values) for sheet in wb])
            self.assertNotIn(report["token"], text)
            for secret in ["private-one", "PRIVATE-123", "192.0.2."]:
                self.assertNotIn(secret, text + str(report))
        finally:
            wb.close()
        self.assertEqual(self.snap, self.app.snapshot())
        self.assertEqual(self.app.handle("history", {}), [])

    def test_storage_context_and_client_totals_are_not_trusted(self):
        for bad in [
            dict(project=True),
            dict(demo=0),
            dict(days="3"),
            dict(ids=[1, 1]),
            dict(ids=[True]),
            dict(project=2),
            dict(requiredTB=1),
            dict(path="x"),
            dict(ids=[1, 3]),
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.app.handle("storage", self.params | bad)
        p = dict(**self.ctx, token=self.estimate()["token"], path=str(self.file))
        for change in [
            dict(project=True),
            dict(demo=True),
            dict(token="a" * 32),
            dict(rows=[]),
            dict(path="out.csv"),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.app.handle("storageExport", p | change)
        self.assertFalse(self.file.exists())

    def test_superseded_or_changed_preview_cannot_export(self):
        for action, p in [
            ("storage", self.params),
            ("storage", self.params | dict(margin=-1)),
            ("save", dict(rows=[dict(id=1, name="changed")])),
            ("state", dict(project=1)),
        ]:
            token = self.estimate()["token"]
            if p.get("margin") == -1:
                with self.assertRaises(ValueError):
                    self.app.handle(action, p)
            else:
                self.app.handle(action, p)
            with self.subTest(action=action), self.assertRaises(ValueError):
                self.app.handle(
                    "storageExport", dict(**self.ctx, token=token, path=str(self.file))
                )
        self.assertFalse(self.file.exists())

    def test_backups_include_all_projects_and_reopen_independently(self):
        self.app.db.record(1, [dict(id=1, status="offline", detail="timeout")])
        self.app.handle("project", dict(name="B"))
        self.app.handle("save", dict(rows=[self.rows[0]]))
        path = self.root / "副本.sqlite3"
        payload = dict(project=2, demo=False, confirmed=True, path=str(path))
        result = self.app.handle("backup", payload)
        self.assertEqual(
            result, dict(projects=2, devices=4, batches=1, bytes=path.stat().st_size)
        )
        self.assertEqual(self.app.handle("verifyBackup", payload), result)
        self.app.handle("remove", dict(ids=[4]))
        copy = Engine(path)
        self.addCleanup(copy.close)
        self.assertEqual(len(copy.snapshot()["devices"]), 3)
        self.assertEqual(len(copy.handle("history", {})), 1)
        self.assertEqual(len(copy.handle("state", dict(project=2))["devices"]), 1)
        with self.assertRaises(ValueError):
            self.app.handle("backup", payload)
        self.assertEqual(len(self.app.snapshot()["devices"]), 0)

    def test_backup_requires_real_user_selection_and_separate_path(self):
        path = self.root / "copy.sqlite3"
        payload = dict(**self.ctx, confirmed=True, path=str(path))
        for action in ["backup", "verifyBackup"]:
            for delta in [
                dict(project=True),
                dict(project=99),
                dict(demo=0),
                dict(confirmed=1),
                dict(path=str(self.db)),
                dict(path=""),
                dict(extra=42),
            ]:
                with (
                    self.subTest(action=action, delta=delta),
                    self.assertRaises(ValueError),
                ):
                    self.app.handle(action, payload | delta)
        self.app.handle("demo", dict(enabled=True))
        for action in ["backup", "verifyBackup"]:
            with self.assertRaises(ValueError):
                self.app.handle(
                    action, payload | dict(project=self.app.project, demo=True)
                )
        self.assertFalse(path.exists())

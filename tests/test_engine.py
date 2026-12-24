import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine
from core.reports import read_rows


class EngineTests(unittest.TestCase):
    def setUp(self):
        with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
            self.path = Path(tmp.name)
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.addCleanup(self.path.with_suffix(".xlsx").unlink, missing_ok=True)
        self.assertTrue(hasattr(engine, "Engine"))
        self.app = engine.Engine(self.path, True)
        self.addCleanup(self.app.close)

    def call(self, action, **data):
        return self.app.handle(action, data)

    def test_demo_isolated_and_switch_back(self):
        devices = self.call("state")["devices"]
        self.assertEqual(len(devices), 100)
        self.assertFalse(self.path.exists())
        with (
            patch("core.onvif.read_device", side_effect=AssertionError()),
            patch("core.onvif.announcements", side_effect=AssertionError()),
        ):
            self.call("check", ids=[devices[0]["id"]], confirmed=True)
            self.call("listen")
        self.assertEqual(len(self.call("history")[0]["results"]), 1)
        self.assertEqual(self.call("demo", enabled=False)["devices"], [])
        self.call("save", rows=[dict(name="前门", ip="192.168.10.3")])
        self.call("demo", enabled=True)
        self.assertEqual(self.call("demo", enabled=False)["devices"][0]["name"], "前门")

    def test_project_group_export_preview(self):
        state = self.call("project", name="夜班")
        self.assertEqual(state["devices"], [])
        state = self.call("save", rows=[dict(name="北门", ip="192.168.10.3")])
        ids = [state["devices"][0]["id"]]
        self.call("group", ids=ids, group="出入口")
        file = str(self.path.with_suffix(".xlsx"))
        self.call("export", path=file, ids=ids)
        self.assertEqual(read_rows(file)[0]["group"], "出入口")
        self.call("remove", ids=ids)
        rows = self.call("import", path=file)
        self.assertEqual(rows[0]["name"], "北门")
        self.assertEqual(self.call("state")["devices"], [])
        self.assertEqual(
            self.call("save", rows=rows)["devices"][0]["status"], "unknown"
        )

    def test_explicit_check_and_progress(self):
        self.call("demo", enabled=False)
        state = self.call("save", rows=[dict(name="南门", ip="192.168.10.2")])
        ids = [state["devices"][0]["id"]]
        with self.assertRaises(ValueError):
            self.call("check", ids=ids)
        with self.assertRaises(ValueError):
            self.call("check", ids=ids * 2, confirmed=True)
        progress = []

        def response(row):
            return dict(id=row["id"], status="online", model="CQ-1", detail="已读取")

        with patch("core.onvif.read_device", response):
            state = self.app.handle(
                "check", dict(ids=ids, confirmed=True), progress.append
            )
        self.assertEqual(state["devices"][0]["model"], "CQ-1")
        self.assertEqual(progress[-1]["done"], 1)
        self.assertEqual(self.call("history")[0]["results"][0]["name"], "南门")

    def test_plan_conflicts_and_subnet(self):
        self.call("demo", enabled=False)
        state = self.call(
            "save", rows=[dict(name=str(i), ip=f"192.168.20.{i}") for i in range(1, 4)]
        )
        ids = [d["id"] for d in state["devices"]][:2]
        plan = self.call("plan", ids=ids, start="192.168.20.3", prefix=24)
        self.assertTrue(plan[0]["conflict"])
        self.assertFalse(plan[1]["conflict"])
        self.assertEqual(plan[1]["next"], "192.168.20.4")
        with self.assertRaises(ValueError):
            self.call("plan", ids=ids, start="192.168.20.254", prefix=24)
        self.assertEqual(state["devices"], self.call("state")["devices"])

    def test_unknown_command_and_invalid_id(self):
        with self.assertRaises(ValueError):
            self.call("unrecognized")
        with self.assertRaises(ValueError):
            self.call("check", ids=[999999], confirmed=True)
        with self.assertRaises(ValueError):
            self.call("export", ids=[], path="missing")

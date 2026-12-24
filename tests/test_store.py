"""Tests use temporary SQLite databases and documentation IP addresses."""

import tempfile
import unittest
from pathlib import Path

from core.store import Store, normalize


def device(number, **fields):
    return {"name": f"入口 {number}", "ip": f"192.0.2.{number}", **fields}


class NormalizeTests(unittest.TestCase):
    def test_clean_row_ignores_untrusted_status_and_secrets(self):
        row = normalize(device(1, name="  正门  ", password="example", status="online"))
        self.assertEqual(row, {
            "name": "正门", "ip": "192.0.2.1", "port": 80, "https": False,
            "serial": "", "model": "", "group": "", "firmware": "",
        })

    def test_imported_types(self):
        row = normalize(device(1, id=2, port="443", https="是", serial="0000199"))
        self.assertEqual((row.get("id"), row.get("port"), row.get("serial")), (2, 443, "0000199"))
        self.assertIs(row["https"], True)
        self.assertIs(normalize(device(1, https="false"))["https"], False)

    def test_reject_invalid_addresses(self):
        for ip in ("", "::1", "example.org", "127.1.2.3", "0.0.0.0", "0.1.2.3",
                   "224.0.0.1", "255.255.255.255", "192.0.2.001", "192.0.2.999",
                   "192.0.2.1:80", "192.0.2.1/24", "192.0.2.1\nfoo", 123):
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                normalize(device(1, ip=ip))

    def test_reject_invalid_field_values(self):
        for fields in ({"name": " "}, {"name": "a" * 81}, {"model": "a" * 129},
                       {"serial": "a\0b"}, {"port": 0}, {"port": 65536},
                       {"port": True}, {"port": 1.2}, {"port": "abcd"}, {"id": -1},
                       {"https": "2"}, {"https": {}}, {"group": ["test"]}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                normalize(device(1, **fields))


class ProjectTests(unittest.TestCase):
    def test_persist_across_launches(self):
        with tempfile.NamedTemporaryFile(suffix="现场.sqlite3", delete=False) as f:
            path = Path(f.name)
        self.addCleanup(path.unlink)
        db = Store(path)
        try:
            self.assertEqual(db.projects(), [{"id": 1, "name": "默认项目"}])
            project = db.create_project("  园区二期  ")
            self.assertNotEqual(project, 1)
        finally:
            db.close()
        reopened = Store(path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.projects(), [
            {"id": 1, "name": "默认项目"}, {"id": project, "name": "园区二期"},
        ])

    def test_project_name_validation(self):
        db = Store(":memory:")
        self.addCleanup(db.close)
        for name in ("", "   ", " 默认项目 ", "a" * 61):
            with self.subTest(name=name), self.assertRaises(ValueError):
                db.create_project(name)

    def test_invalid_project_must_not_mean_empty_project(self):
        db = Store(":memory:")
        self.addCleanup(db.close)
        for read in (db.devices, db.history):
            with self.subTest(read=read), self.assertRaises(ValueError):
                read(777)


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.db = Store(":memory:")
        self.addCleanup(self.db.close)
        self.second = self.db.create_project("二期")
        self.ids = self.db.save(1, [device(1, serial="001", port=443, https=True), device(2)])

    def test_default_status_and_typed_fields(self):
        self.assertEqual(len(self.ids), 2)
        first, second = self.db.devices(1)
        self.assertEqual(first, {
            "id": self.ids[0], "name": "入口 1", "ip": "192.0.2.1",
            "model": "", "group": "", "serial": "001", "firmware": "",
            "https": True, "port": 443, "status": "unknown", "detail": "", "checked": "",
        })
        self.assertIs(first["https"], True)
        self.assertIs(second["https"], False)

    def test_allow_repeated_ip_in_another_project_only(self):
        self.db.save(self.second, [device(1)])
        with self.assertRaisesRegex(ValueError, "第 2 行.*192.0.2.1"):
            self.db.save(1, [device(3), device(1)])
        self.assertEqual(len(self.db.devices(1)), 2)
        self.assertEqual(len(self.db.devices(self.second)), 1)

    def test_validate_batch_before_writing(self):
        for last in (device(3), device(4, ip="0.0.0.0"), device(4, port=0),
                     device(4, id=999), None):
            with self.subTest(last=last), self.assertRaisesRegex(ValueError, "第 2 行"):
                self.db.save(1, [device(3), last])
        self.assertEqual(len(self.db.devices(1)), 2)

    def test_swap_preserves_unedited_fields_and_ids(self):
        self.assertEqual(len(self.ids), 2)
        a, b = self.ids
        ids = self.db.save(1, [device(1, id=b), device(2, id=a)])
        self.assertEqual(ids, [b, a])
        first, second = self.db.devices(1)
        self.assertEqual((first["id"], first["ip"], first["serial"], first["port"]),
                         (a, "192.0.2.2", "001", 443))
        self.assertEqual((second["id"], second["ip"]), (b, "192.0.2.1"))

    def test_reject_duplicate_device_updates(self):
        self.assertEqual(len(self.ids), 2)
        with self.assertRaisesRegex(ValueError, "第 2 行"):
            self.db.save(1, [device(3, id=self.ids[0]), device(4, id=self.ids[0])])
        self.assertEqual(self.db.devices(1)[0]["ip"], "192.0.2.1")

    def test_remove_is_atomic_scoped_and_does_not_recycle_ids(self):
        self.assertEqual(len(self.ids), 2)
        with self.assertRaises(ValueError):
            self.db.remove(self.second, self.ids)
        with self.assertRaises(ValueError):
            self.db.remove(1, [self.ids[0], 99])
        self.assertEqual(len(self.db.devices(1)), 2)
        self.db.remove(1, self.ids)
        self.assertEqual(self.db.devices(1), [])
        self.assertNotIn(self.db.save(1, [device(2)])[0], self.ids)

    def test_empty_batches_do_not_report_success(self):
        for method in (self.db.save, self.db.record, self.db.remove):
            with self.subTest(method=method), self.assertRaises(ValueError):
                method(1, [])


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.db = Store(":memory:")
        self.addCleanup(self.db.close)
        self.a, self.b = self.db.save(1, [device(6, serial="001"), device(7)])
        self.online = dict(id=self.a, status="online", detail="收到设备信息",
                           model="CX1", firmware="2.5", serial="", password="never-save")
        self.offline = dict(id=self.b, status="offline", detail="超时")

    def test_only_nonempty_device_information_is_updated(self):
        self.db.record(1, [self.online, self.offline])
        a, b = self.db.devices(1)
        self.assertEqual((a["status"], a["model"], a["firmware"], a["serial"]),
                         ("online", "CX1", "2.5", "001"))
        self.assertRegex(a["checked"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        self.assertEqual((b["status"], b["detail"], b["checked"]), ("offline", "超时", a["checked"]))
        self.db.record(1, [dict(id=self.a, status="error", detail="授权不足")])
        latest = self.db.devices(1)[0]
        self.assertEqual((latest["model"], latest["status"]), ("CX1", "error"))

    def test_history_snapshots_only_public_fields_even_after_delete(self):
        task = self.db.record(1, [self.online])
        self.db.remove(1, [self.a])
        history = self.db.history(1)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["id"], task)
        self.assertTrue(history[0]["time"])
        self.assertEqual(history[0]["results"], [
            {"id": self.a, "name": "入口 6", "ip": "192.0.2.6",
             "status": "online", "detail": "收到设备信息"}
        ])

    def test_edits_keep_results_until_connection_changes(self):
        for key, value in [("ip", "192.0.2.9"), ("https", True), ("port", 8081)]:
            with self.subTest(key=key):
                self.db.record(1, [self.online])
                self.db.save(1, [dict(id=self.a, name="改名", status="unknown")])
                current = self.db.devices(1)[0]
                self.assertEqual(current["status"], "online")
                self.db.save(1, [dict(current, **{key: value})])
                row = self.db.devices(1)[0]
                self.assertEqual((row["status"], row["detail"], row["checked"]), ("unknown", "", ""))

    def test_invalid_result_rolls_back_entire_task(self):
        for last in (self.online, dict(self.offline, id=77), dict(self.offline, status="up"), {}):
            with self.subTest(last=last), self.assertRaisesRegex(ValueError, "第 2 行"):
                self.db.record(1, [self.online, last])
        self.assertEqual(self.db.history(1), [])
        self.assertEqual(self.db.devices(1)[0]["status"], "unknown")

    def test_recent_thirty_tasks_are_separate_per_project(self):
        other = self.db.create_project("校区")
        key, = self.db.save(other, [device(6)])
        saved = self.db.record(other, [dict(self.online, id=key)])
        tasks = [self.db.record(1, [self.offline]) for _ in range(35)]
        self.assertEqual([t["id"] for t in self.db.history(1)], tasks[-1:-31:-1])
        self.assertEqual([t["id"] for t in self.db.history(other)], [saved])

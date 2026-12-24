"""Only synthetic project databases are created under a unique temporary directory."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from core import backup
from core.store import Store


class BackupTests(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.gettempdir()) / f"CamQuay-backup-{uuid4().hex}"
        root.mkdir()
        self.addCleanup(self.clean, root)
        self.source = root / "live.sqlite3"
        self.dest = root / "备份 #1 %.sqlite3"
        self.store = Store(self.source)
        self.addCleanup(self.store.close)
        self.conn = self.store._db

    @staticmethod
    def clean(root):
        for file in root.iterdir():
            file.unlink()
        root.rmdir()

    def create(self):
        return backup.create_backup(self.conn, self.dest)

    def test_empty_inventory_is_an_independent_read_only_backup(self):
        counts = self.create()
        before = self.dest.read_bytes()
        mtime = self.dest.stat().st_mtime_ns
        self.store.create_project("仅源库新增")
        self.assertEqual(counts, dict(projects=1, devices=0, batches=0, bytes=len(before)))
        self.assertEqual(backup.verify_backup(str(self.dest)), counts)
        self.assertEqual(self.dest.read_bytes(), before)
        self.assertEqual(self.dest.stat().st_mtime_ns, mtime)
        self.assertEqual(set(self.dest.parent.iterdir()), {self.source, self.dest})

    def test_all_projects_preserve_history_sequence_and_brand_evidence(self):
        project = self.store.create_project("私密项目")
        for key in (1, project):
            a, b = self.store.save(key, [
                dict(name="正门", ip="192.0.2.1", port=443, https=True),
                dict(name="侧门", ip="192.0.2.2"),
            ])
            self.store.record(key, [dict(id=a, status="online", manufacturer="hikvision")])
            self.store.remove(key, [b])
        source = self.source.read_bytes()
        counts = self.create()
        self.assertEqual(self.source.read_bytes(), source)
        self.assertEqual(counts, dict(projects=2, devices=2, batches=2, bytes=self.dest.stat().st_size))
        self.assertEqual(backup.verify_backup(self.dest), counts)
        with closing(Store(self.dest)) as copied:
            self.assertEqual(copied.projects(), self.store.projects())
            for key in (1, project):
                self.assertEqual(copied.devices(key), self.store.devices(key))
                self.assertEqual(copied.history(key), self.store.history(key))
                self.assertEqual(copied.manufacturers(key, copied.devices(key)),
                                 self.store.manufacturers(key, self.store.devices(key)))
            self.assertGreater(copied.save(1, [dict(name="新设备", ip="192.0.2.3")])[0], b)

    def test_deleted_pages_are_not_archived_and_source_is_not_vacuumed(self):
        self.conn.execute("PRAGMA secure_delete=OFF")
        marker = "REMOVE-THIS-FROM-SLACK"
        with self.conn:
            self.conn.execute("INSERT INTO tasks(project,time,results) VALUES(1, '', ?)", (marker * 5000,))
            self.conn.execute("DELETE FROM tasks")
        source = self.source.read_bytes()
        self.assertIn(marker.encode(), source)
        self.create()
        self.assertNotIn(marker.encode(), self.dest.read_bytes())
        self.assertEqual(source, self.source.read_bytes())

    def test_uncommitted_writes_neither_commit_nor_block(self):
        self.conn.execute("INSERT INTO projects(name) VALUES('pending')")
        with self.assertRaises(ValueError):
            self.create()
        self.assertTrue(self.conn.in_transaction)
        self.assertFalse(self.dest.exists())
        self.conn.rollback()

    def test_never_overwrite_any_file_including_source(self):
        self.dest.write_bytes(b"keep")
        for path in (self.source, self.dest):
            content = path.read_bytes()
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                backup.create_backup(self.conn, path)
            self.assertEqual(path.read_bytes(), content)

    def test_reject_missing_wrong_extension_and_data_streams(self):
        for name in ("bad.exe", "a.sqlite3.txt", "note:stream.sqlite3", "nul.sqlite3", "COM1.sqlite3", "bad.db"):
            path = self.dest.with_name(name)
            with self.subTest(name=name), self.assertRaises(ValueError):
                backup.create_backup(self.conn, path)
            with self.assertRaises(ValueError):
                backup.verify_backup(path)
        with self.assertRaises(ValueError):
            backup.verify_backup(self.dest)
        self.assertEqual(list(self.dest.parent.iterdir()), [self.source])

    def test_write_and_validation_failure_leave_no_partial_backup(self):
        for dependency in ("os.fsync", "verify_backup"):
            with self.subTest(dependency=dependency), patch(
                f"core.backup.{dependency}", side_effect=OSError("private-path-secret")
            ), self.assertRaises(ValueError) as error:
                self.create()
            self.assertNotIn("private-path-secret", str(error.exception))
            self.assertEqual(list(self.dest.parent.iterdir()), [self.source])

    def test_destination_created_during_validation_survives(self):
        verify = backup.verify_backup

        def concurrent_write(temp):
            self.dest.write_bytes(b"original")
            return verify(temp)

        with patch("core.backup.verify_backup", side_effect=concurrent_write), self.assertRaises(ValueError):
            self.create()
        self.assertEqual(self.dest.read_bytes(), b"original")
        self.assertEqual(set(self.dest.parent.iterdir()), {self.source, self.dest})

    def test_size_limit_applies_to_create_and_verify(self):
        with patch.object(backup, "MAX_BYTES", 1024), self.assertRaisesRegex(ValueError, "256 MiB"):
            self.create()
        self.assertFalse(self.dest.exists())
        self.create()
        with patch.object(backup, "MAX_BYTES", 1024), self.assertRaisesRegex(ValueError, "256 MiB"):
            backup.verify_backup(self.dest)

    def test_sidecars_refused_without_modification(self):
        for extension in ("-wal", "-journal", "-shm"):
            path = self.dest.with_name(f"{extension}.sqlite3")
            companion = Path(str(path) + extension)
            companion.write_bytes(b"unrelated")
            with self.assertRaises(ValueError):
                backup.create_backup(self.conn, path)
            self.assertFalse(path.exists())
            path.write_bytes(self.source.read_bytes())
            with self.assertRaises(ValueError):
                backup.verify_backup(path)
            self.assertEqual(companion.read_bytes(), b"unrelated")

    def test_read_only_rejection_of_truncated_appended_and_non_database_files(self):
        original = self.source.read_bytes()
        for data in (b"", b"private-value", original[:100], original[:-4096], original + b"extra"):
            self.dest.write_bytes(data)
            with self.assertRaises(ValueError) as error:
                backup.verify_backup(self.dest)
            self.assertNotIn("private-value", str(error.exception))
            self.assertNotIn(self.dest.name, str(error.exception))
            self.assertEqual(data, self.dest.read_bytes())

    def test_reject_unknown_schema_before_accessing_any_user_tables(self):
        for statement in (
            "CREATE TRIGGER extra AFTER INSERT ON projects BEGIN SELECT 1; END",
            "CREATE VIEW extra AS SELECT * FROM projects",
            "ALTER TABLE tasks ADD COLUMN extra TEXT",
            "DROP INDEX task_order",
            "CREATE TABLE extra(name TEXT)",
        ):
            self.dest.write_bytes(self.source.read_bytes())
            with closing(sqlite3.connect(self.dest)) as db:
                db.execute(statement)
                db.commit()
                with self.assertRaises(ValueError):
                    backup.create_backup(db, self.dest.with_name("other.sqlite3"))
            with self.subTest(statement=statement), self.assertRaises(ValueError):
                backup.verify_backup(self.dest)
        self.assertEqual(set(self.dest.parent.iterdir()), {self.source, self.dest})

    def test_virtual_tables_are_not_permitted(self):
        if not self.conn.execute("SELECT sqlite_compileoption_used('ENABLE_FTS5')").fetchone()[0]:
            self.skipTest("SQLite build lacks FTS5")
        self.conn.execute("CREATE VIRTUAL TABLE extra USING fts5(note)")
        with self.assertRaises(ValueError):
            self.create()
        with self.assertRaises(ValueError):
            backup.verify_backup(self.source)
        self.assertFalse(self.dest.exists())

    def test_verification_connection_is_read_only_and_cannot_attach_other_databases(self):
        self.create()
        check = backup._check_schema

        def inspect(db):
            self.assertEqual(db.execute("PRAGMA query_only").fetchone(), (1,))
            self.assertEqual(db.getlimit(sqlite3.SQLITE_LIMIT_ATTACHED), 0)
            self.assertEqual(db.execute("PRAGMA database_list").fetchall(), [(0, 'main', '')])
            check(db)
            self.assertEqual(db.execute("PRAGMA trusted_schema").fetchone(), (0,))
            with self.assertRaises(sqlite3.DatabaseError):
                db.execute("SELECT random()")

        with patch("core.backup._check_schema", side_effect=inspect):
            backup.verify_backup(self.dest)

    def test_foreign_key_missing_default_project_and_malformed_task_rejected(self):
        for statement in (
            "INSERT INTO tasks(project,time,results) VALUES(77,'','[{}]')",
            "DELETE FROM projects",
            "INSERT INTO tasks(project,time,results) VALUES(1,'','private-broken-history')",
            "INSERT INTO tasks(project,time,results) VALUES(1,'','{}')",
        ):
            self.dest.write_bytes(self.source.read_bytes())
            with closing(sqlite3.connect(self.dest)) as db:
                db.execute("PRAGMA foreign_keys=OFF")
                db.execute(statement)
                db.commit()
            with self.subTest(statement=statement):
                with self.assertRaises(ValueError) as error:
                    backup.verify_backup(self.dest)
                self.assertNotIn("private-broken-history", str(error.exception))

    def test_malformed_history_entries_cannot_pass_backup_or_verification(self):
        old = dict(id=1, name="旧设备", ip="192.0.2.1", status="online", detail="")
        cases = (None, {}, dict(old, id=True), dict(old, id=[]), dict(old, detail=None),
                 dict(old, status="broken"), dict(old, manufacturer=[]), dict(old, identity=7))
        for index, item in enumerate(cases):
            with self.subTest(item=item):
                self.dest = self.source.with_name(f"invalid-{index}.sqlite3")
                with self.conn:
                    self.conn.execute("DELETE FROM tasks")
                    self.conn.execute("INSERT INTO tasks(project,time,results) VALUES(1, '', ?)",
                                       (json.dumps([old, item]),))
                with self.assertRaises(ValueError):
                    self.create()
                self.assertFalse(self.dest.exists())
                with self.assertRaises(ValueError):
                    backup.verify_backup(self.source)

    def test_history_without_brand_fields_can_be_restored_after_device_removal(self):
        old = dict(id=15, name="旧设备", ip="192.0.2.1", status="online", detail="")
        with self.conn:
            self.conn.execute("INSERT INTO tasks(project,time,results) VALUES(1, '', ?)",
                              (json.dumps([old]),))
        self.assertEqual(self.create()["batches"], 1)
        with closing(Store(self.dest)) as restored:
            self.assertEqual(restored.history(1)[0]["results"], [old])

    def test_wal_commits_are_included_in_compact_standalone_snapshot(self):
        self.assertEqual(self.conn.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        self.store.create_project("已提交项目")
        self.assertEqual(self.create()["projects"], 2)
        self.assertEqual(backup.verify_backup(self.dest)["projects"], 2)
        self.assertEqual(self.conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")

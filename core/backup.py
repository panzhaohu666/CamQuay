"""Standalone, compact SQLite snapshots. No restore operation or changes to the source."""
import json
import os
import re
import sqlite3
from contextlib import closing
from functools import cache
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile


MAX_BYTES = 256 * 1024 * 1024
_INVALID = "备份不完整、已损坏或结构与当前版本不兼容。"
_TOO_LARGE = "项目库或备份超过 256 MiB，无法在内存中安全处理。"
_EXISTS = "备份文件已存在，请选择新的文件名。"


def _path(path):
    target = Path(path)
    reserved = os.path.isreserved(target) if hasattr(os.path, "isreserved") else PureWindowsPath(target).is_reserved()
    if (target.suffix.lower() != ".sqlite3" or ":" in target.name or target.is_symlink()
            or reserved or "\0" in str(target)):
        raise ValueError("请选择独立的 .sqlite3 文件。")
    if any(os.path.lexists(f"{target}-{ext}") for ext in ("wal", "shm", "journal")):
        raise ValueError("检测到数据库伴随文件，请选择独立的备份文件。")
    return target


def _schema(db):
    return db.execute("SELECT type, name, tbl_name, sql FROM sqlite_schema")


@cache
def _expected_schema():
    # Use the app's own definition, including constraints, indexes and sqlite_sequence.
    from core.store import Store
    with closing(Store(":memory:")) as empty:
        return [tuple(row) for row in _schema(empty._db)]


def _check_history(db):
    # History survives device removal. Older versions omitted the brand fields.
    for (raw,) in db.execute("SELECT results FROM tasks"):
        if not isinstance(raw, str):
            raise ValueError(_INVALID)
        try:
            entries = json.loads(raw)
        except (ValueError, RecursionError):
            raise ValueError(_INVALID) from None
        if not isinstance(entries, list) or not entries:
            raise ValueError(_INVALID)
        for item in entries:
            if (not isinstance(item, dict) or type(item.get("id")) is not int
                    or not 1 <= item["id"] < 2**63
                    or any(not isinstance(item.get(k), str) for k in ("name", "ip", "detail"))
                    or item.get("status") not in ("online", "offline", "error", "unknown")):
                raise ValueError(_INVALID)
            if "manufacturer" in item or "identity" in item:
                if (item["status"] != "online"
                        or item.get("manufacturer") not in ("hikvision", "dahua", "uniview", "generic")
                        or not isinstance(item.get("identity"), str)
                        or not re.fullmatch("[0-9a-f]{64}", item["identity"])):
                    raise ValueError(_INVALID)


def _check_schema(db):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA temp_store=MEMORY")
    if hasattr(db, "setconfig"):
        db.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
        db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_VIEW, False)
    limit = db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
    expected = _expected_schema()
    rows = _schema(db).fetchmany(len(expected) + 1)
    if len(rows) != len(expected) or set(rows) != set(expected):
        raise ValueError(_INVALID)
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, limit)
    if (db.execute("PRAGMA integrity_check(1)").fetchone() != ("ok",)
            or db.execute("PRAGMA foreign_key_check").fetchone()
            or not db.execute("SELECT 1 FROM projects WHERE id=1").fetchone()):
        raise ValueError(_INVALID)
    _check_history(db)


def _allow_read(action, name, argument, database, origin):
    # No trigger/view bodies, extensions, dynamic SQL or additional databases.
    if origin is None and (
        action == sqlite3.SQLITE_SELECT
        or action == sqlite3.SQLITE_READ and name in ("sqlite_master", "projects", "devices", "tasks")
        or action == sqlite3.SQLITE_FUNCTION and argument == "count"
        or action == sqlite3.SQLITE_PRAGMA and (name, argument) in (
            ("query_only", None), ("database_list", None), ("trusted_schema", None),
            ("temp_store", "MEMORY"), ("trusted_schema", "OFF"),
            ("integrity_check", "1"), ("foreign_key_check", None), ("page_count", None), ("page_size", None)
        )
    ):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def verify_backup(path):
    """Read an independent copy without opening the chosen path as a live SQLite database."""
    try:
        target = _path(path)
        if not target.is_file():
            raise ValueError("请选择已有的备份文件。")
        size = target.stat().st_size
        if size > MAX_BYTES:
            raise ValueError(_TOO_LARGE)
        with target.open("rb") as stream:
            data = stream.read(size + 1)
        if (size < 512 or len(data) != size or not data.startswith(b"SQLite format 3\0")
                or data[18:20] != b"\x01\x01"):
            raise ValueError(_INVALID)
        with closing(sqlite3.connect(":memory:")) as db:
            db.deserialize(data)
            del data
            db.execute("PRAGMA query_only=ON")
            db.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
            db.set_authorizer(_allow_read)
            _check_schema(db)
            pages = db.execute("PRAGMA page_count").fetchone()[0]
            if pages * db.execute("PRAGMA page_size").fetchone()[0] != size:
                raise ValueError(_INVALID)
            return dict(projects=db.execute("SELECT count(*) FROM projects").fetchone()[0],
                        devices=db.execute("SELECT count(*) FROM devices").fetchone()[0],
                        batches=db.execute("SELECT count(*) FROM tasks").fetchone()[0], bytes=size)
    except (sqlite3.Error, OSError, UnicodeError, MemoryError):
        raise ValueError(_INVALID) from None


def _snapshot(connection):
    if connection.in_transaction:
        raise ValueError("项目库正在写入，请稍后重试。")
    page_size = connection.execute("PRAGMA main.page_size").fetchone()[0]

    def progress(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise ValueError("项目库正在使用，请稍后重试。")
        if total * page_size > MAX_BYTES:
            raise ValueError(_TOO_LARGE)

    with closing(sqlite3.connect(":memory:")) as db:
        connection.backup(db, pages=256, progress=progress)
        _check_schema(db)
        # Compact only the copy. Removed rows must not survive in unused pages.
        db.execute("VACUUM")
        return db.serialize()


def create_backup(connection, path):
    """Verify the staged bytes before publishing, without ever replacing a destination."""
    try:
        target = _path(path)
        if os.path.lexists(target):
            raise ValueError(_EXISTS)
        data = _snapshot(connection)
        temp = None
        try:
            with NamedTemporaryFile(dir=target.parent, suffix=".sqlite3", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            del data
            counts = verify_backup(temp)
            _path(target)
            if os.name == "nt":
                os.rename(temp, target)  # Windows refuses an existing destination.
                temp = None
            else:
                os.link(temp, target)
            return counts
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    except FileExistsError:
        raise ValueError(_EXISTS) from None
    except (OSError, sqlite3.Error, UnicodeError, MemoryError):
        raise ValueError("备份失败，请检查项目库、文件权限和可用空间。") from None

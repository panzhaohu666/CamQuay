"""Local, project-scoped device inventory and check history."""

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from ipaddress import IPv4Address


def _text(value, label, limit, *, required=False):
    if value is None:
        value = ""
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]", value):
        raise ValueError(f"{label}含无效字符")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{label}不能为空")
    if len(value) > limit:
        raise ValueError(f"{label}最多 {limit} 个字符")
    return value


def _number(value, label="设备编号", limit=2**63 - 1):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value.strip()):
        value = int(value)
    if type(value) is not int or not 1 <= value <= limit:
        raise ValueError(f"{label}须为 1–{limit} 的整数")
    return value


def _https(value):
    if value is None:
        return False
    flag = str(value).strip().lower()
    if flag in ("true", "1", "是", "https"):
        return True
    if flag in ("false", "0", "否", "http", ""):
        return False
    raise ValueError("HTTPS 请填写是或否")


def normalize(row):
    """Validate editable fields. Never import reported check results or credentials."""
    if not isinstance(row, dict):
        raise ValueError("设备格式错误")
    try:
        ip = IPv4Address(str(row.get("ip", "")).strip())
    except ValueError:
        raise ValueError("请填写有效的 IPv4 地址") from None
    if ip.packed[0] in (0, 127) or ip.is_multicast or ip.is_reserved:
        raise ValueError("请填写可用的 IPv4 单播地址")
    port = row.get("port")
    data = {
        "ip": str(ip),
        "name": _text(row.get("name"), "设备名称", 80, required=True),
        "group": _text(row.get("group"), "分组", 80),
        "model": _text(row.get("model"), "型号", 128),
        "serial": _text(row.get("serial"), "序列号", 128),
        "firmware": _text(row.get("firmware"), "固件版本", 128),
        "port": 80 if port in ("", None) else _number(port, "端口", 65535),
        "https": _https(row.get("https")),
    }
    if row.get("id") is not None:
        data["id"] = _number(row["id"])
    return data


@contextmanager
def _at(index):
    try:
        yield
    except ValueError as exc:
        raise ValueError(f"第 {index} 行：{exc}") from exc


def _take(devices, key):
    item = devices.pop(_number(key), None)
    if item is None:
        raise ValueError("设备不存在于本项目或被重复选择")
    return item


def _identity(row):
    # Keep the raw serial number out of the historical summary.
    fields = [row[k] for k in ("ip", "port", "https", "model", "serial")]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


class Store:
    def __init__(self, path):
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE
            );
            INSERT OR IGNORE INTO projects (id, name) VALUES (1, '默认项目');
            CREATE TABLE IF NOT EXISTS devices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project INTEGER NOT NULL REFERENCES projects(id),
                name TEXT NOT NULL, ip TEXT NOT NULL, zone TEXT NOT NULL,
                model TEXT NOT NULL, serial TEXT NOT NULL, firmware TEXT NOT NULL,
                port INTEGER NOT NULL, https INTEGER NOT NULL,
                status TEXT NOT NULL, detail TEXT NOT NULL, checked TEXT NOT NULL,
                UNIQUE (project, ip)
            );
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY,
                project INTEGER NOT NULL REFERENCES projects(id),
                time TEXT NOT NULL, results TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS task_order ON tasks(project, id);
        """)

    def close(self):
        self._db.close()

    def backup(self, path):
        from .backup import create_backup

        return create_backup(self._db, path)

    def projects(self):
        return [dict(r) for r in self._db.execute("SELECT id, name FROM projects ORDER BY id")]

    def create_project(self, name):
        name = _text(name, "项目名称", 60, required=True)
        with self._db:
            try:
                return self._db.execute("INSERT INTO projects(name) VALUES (?)", (name,)).lastrowid
            except sqlite3.IntegrityError:
                raise ValueError("该项目名称已存在") from None

    def require_project(self, project):
        key = _number(project, "项目编号")
        if not self._db.execute("SELECT 1 FROM projects WHERE id = ?", (key,)).fetchone():
            raise ValueError("项目不存在，请重新选择")

    def devices(self, project, *, ids=None):
        self.require_project(project)
        sql = """
            SELECT id, name, ip, zone AS "group", model, serial, firmware,
                   port, https, status, detail, checked
            FROM devices WHERE project = ?
        """
        params = [project]
        if ids is not None:
            if not ids:
                return []
            sql += " AND id IN (" + ",".join("?" for _ in ids) + ")"
            params.extend(ids)
        rows = self._db.execute(sql + " ORDER BY id", params)
        rows.row_factory = None
        columns = [c[0] for c in rows.description]
        devices = []
        for row in rows:
            item = dict(zip(columns, row))
            item["https"] = bool(item["https"])
            devices.append(item)
        return devices

    @contextmanager
    def _batch(self, project, rows, *, subset=False):
        if not isinstance(rows, list) or not rows:
            raise ValueError("请至少选择一台设备")
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            ids = None
            if subset and len(rows) <= 100:
                keys = [row.get("id") if isinstance(row, dict) else row for row in rows]
                # Leave malformed or legacy string IDs to the usual row-level validation.
                if all(type(k) is int and 0 < k < 2**63 for k in keys):
                    ids = keys
            yield {d["id"]: d for d in self.devices(project, ids=ids)}

    def change_ip(self, project, original, address):
        """Commit a verified address only if the original endpoint is still current."""
        ip = normalize({"name": original["name"], "ip": address})["ip"]
        with self._db:
            changed = self._db.execute(
                """UPDATE devices SET ip=?, status='unknown', checked='', detail=''
                   WHERE project=? AND id=? AND ip=? AND port=? AND https=?""",
                (ip, project, original["id"], original["ip"], original["port"], original["https"]),
            )
            if changed.rowcount != 1:
                raise ValueError("台账中的连接参数已变化")

    def save(self, project, rows):
        """Replace edited rows within one transaction so address swaps are valid."""
        with self._batch(project, rows) as remaining:
            prepared = []
            for i, row in enumerate(rows, 1):
                with _at(i):
                    if not isinstance(row, dict):
                        raise ValueError("设备格式错误")
                    key = row.get("id")
                    old = _take(remaining, key) if key is not None else {}
                    data = normalize(old | row)
                    data.setdefault("id", None)
                    data.update(project=project, status="unknown", checked="", detail="")
                    if all(data[k] == old.get(k) for k in ("ip", "port", "https")):
                        data.update({k: old[k] for k in ("status", "detail", "checked")})
                    prepared.append(data)

            occupied = {d["ip"] for d in remaining.values()}
            for i, d in enumerate(prepared, 1):
                if d["ip"] in occupied:
                    raise ValueError(f"第 {i} 行：IP 地址 {d['ip']} 在本项目或本批次中重复")
                occupied.add(d["ip"])
            self._db.executemany(
                "DELETE FROM devices WHERE project = :project AND id = :id",
                (d for d in prepared if d["id"] is not None),
            )
            sql = """
                INSERT INTO devices (id, project, name, ip, zone, model, serial, firmware,
                                     port, https, status, detail, checked)
                VALUES (:id, :project, :name, :ip, :group, :model, :serial, :firmware,
                        :port, :https, :status, :detail, :checked)
            """
            return [self._db.execute(sql, d).lastrowid for d in prepared]

    def remove(self, project, ids):
        with self._batch(project, ids, subset=True) as remaining:
            for i, key in enumerate(ids, 1):
                with _at(i):
                    item = _take(remaining, key)
                    self._db.execute("DELETE FROM devices WHERE id = ?", (item["id"],))

    def record(self, project, results):
        """Commit all observations together with a bounded, immutable summary."""
        with self._batch(project, results, subset=True) as remaining:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            summary = []
            for i, result in enumerate(results, 1):
                with _at(i):
                    if not isinstance(result, dict):
                        raise ValueError("检查结果格式错误")
                    item = _take(remaining, result.get("id"))
                    status = result.get("status")
                    if status not in ("online", "offline", "error", "unknown"):
                        raise ValueError("无效的检查状态")
                    detail = _text(result.get("detail"), "检查详情", 512)
                    for field in ("model", "serial", "firmware"):
                        value = _text(result.get(field), "设备信息", 128)
                        if value:
                            item[field] = value
                    item.update(status=status, detail=detail, checked=now)
                    self._db.execute("""
                        UPDATE devices SET status=:status, checked=:checked, detail=:detail,
                            model=:model, serial=:serial, firmware=:firmware WHERE id=:id
                    """, item)
                    entry = {k: item[k] for k in ("id", "name", "ip", "status", "detail")}
                    brand = result.get("manufacturer")
                    if status == "online" and brand in ("hikvision", "dahua", "uniview", "generic"):
                        entry.update(manufacturer=brand, identity=_identity(item))
                    summary.append(entry)

            task = self._db.execute(
                "INSERT INTO tasks(project, time, results) VALUES (?, ?, ?)",
                (project, now, json.dumps(summary, ensure_ascii=False)),
            ).lastrowid
            self._db.execute("""
                DELETE FROM tasks WHERE id IN (
                    SELECT id FROM tasks WHERE project = ? ORDER BY id DESC LIMIT -1 OFFSET 30
                )
            """, (project,))
            return task

    def _history(self, project):
        self.require_project(project)
        rows = self._db.execute("""
            SELECT id, time, results FROM tasks WHERE project = ? ORDER BY id DESC LIMIT 30
        """, (project,))
        for row in rows:
            yield dict(row, results=json.loads(row["results"]))

    def history(self, project):
        tasks = list(self._history(project))
        for task in tasks:
            for entry in task["results"]:
                entry.pop("identity", None)
                entry.pop("manufacturer", None)
        return tasks

    def manufacturers(self, project, devices):
        """Only the latest check of the same device can supply a manufacturer."""
        pending = {row["id"]: row for row in devices if row["status"] == "online"}
        found = {}
        if pending:
            for task in self._history(project):
                for entry in task["results"]:
                    row = pending.pop(entry["id"], None)
                    if (row and entry.get("manufacturer") and entry["status"] == "online"
                            and task["time"] == row["checked"]
                            and entry.get("identity") == _identity(row)):
                        found[row["id"]] = entry["manufacturer"]
                if not pending:
                    break
        return found

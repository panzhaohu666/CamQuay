"""CamQuay desktop engine, JSON Lines over a private stdio pipe."""

import argparse
import ipaddress
import json
import secrets
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from core import adapters, onvif, reports, storage
from core.acceptance import Acceptance
from core.configuration import Configurator, result as config_result
from core.network_flow import NetworkChange
from core.store import Store, normalize


def example_devices():
    areas = ["园区周界", "办公楼", "地下车库", "物流中心", "研发楼"]
    locations = [
        ["东门入口", "南门出口", "西侧围墙", "北门岗亭", "访客通道"],
        ["一楼大堂", "前台接待区", "电梯厅", "走廊东侧", "消防通道"],
        ["车库入口", "车库出口", "负一层坡道", "充电车位", "电梯前室"],
        ["卸货平台", "一号库区", "货运通道", "分拣区", "装车月台"],
        ["研发楼入口", "西侧楼梯", "会议区", "东侧连廊", "设备机房"],
    ]
    for i in range(100):
        area = i % len(areas)
        yield dict(
            name=f"{locations[area][i // 5 % 5]} {i // 25 + 1:02}",
            ip=f"192.0.2.{i + 11}",
            group=areas[area],
            model=["CQ-B420", "CQ-D520", "CQ-P810"][i % 3],
            serial=f"DEMO-{i + 1:06}",
            firmware=f"V2.{i % 4}.3",
        )


def sample_result(row):
    k = row["id"]
    status = (
        "unknown"
        if k % 20 == 0
        else "error"
        if k % 13 == 0
        else "offline"
        if k % 8 == 0
        else "online"
    )
    note = {
        "online": "读取成功",
        "error": "服务要求授权",
        "offline": "设备连接超时",
        "unknown": "暂无结果",
    }
    return dict(id=k, status=status, detail="模拟 · " + note[status])


def address_plan(devices, selected, start, prefix):
    try:
        first = ipaddress.IPv4Address(start)
        prefix = int(prefix)
        if not 8 <= prefix <= 30:
            raise ValueError
        subnet = ipaddress.IPv4Network((first, prefix), strict=False)
    except (TypeError, ValueError):
        raise ValueError("请输入有效的起始 IPv4 地址和 8–30 的前缀长度") from None
    if first == subnet.network_address or int(first) + len(selected) - 1 >= int(
        subnet.broadcast_address
    ):
        raise ValueError("地址包含网络地址、广播地址或超出子网")
    occupied = {d["ip"]: d for d in devices}
    preview = []
    for i, row in enumerate(selected):
        address = str(first + i)
        normalize(dict(name=row["name"], ip=address))
        owner = occupied.get(address)
        conflict = owner["name"] if owner and owner["id"] != row["id"] else ""
        preview.append(
            dict(
                id=row["id"],
                name=row["name"],
                ip=row["ip"],
                next=address,
                conflict=conflict,
            )
        )
    return preview


class Engine:
    def __init__(self, path, demo=False):
        self.path = Path(path)
        self.db = None
        self.local_project = 1
        self.disabled_adapters = {}
        self._switch(demo)

    def close(self):
        if self.db is not None:
            self.db.close()

    def _switch(self, demo):
        if demo:
            db = Store(":memory:")
            key = db.create_project("云岭科技园")
            ids = db.save(key, list(example_devices()))
            brands = ("hikvision", "dahua", "uniview", "generic")
            self.demo_brands = {k: brands[i % len(brands)] for i, k in enumerate(ids)}
            db.record(key, [sample_result(r) for r in db.devices(key) if r["id"] % 20])
        else:
            self.disabled_adapters = {
                k: v for k, v in self.disabled_adapters.items() if not k[0]
            }
            self.path.parent.mkdir(parents=True, exist_ok=True)
            db = Store(self.path)
            key = self.local_project
        self.close()
        self.db, self.project, self.demo = db, key, demo
        self.config = Configurator()
        self.network = NetworkChange()
        self.acceptance = Acceptance()
        self.storage_preview = None

    def snapshot(self):
        devices = self.db.devices(self.project)
        return self._inventory_profiles(devices, profile_ids=set())[0]

    def _inventory_profiles(self, devices, *, profile_ids=None):
        # None requests all profiles. An empty set requests preview templates only.
        candidates = devices
        if profile_ids is not None:
            candidates = (r for r in devices if r["https"] or r["id"] in profile_ids)
        evidence = (
            self.demo_brands
            if self.demo
            else self.db.manufacturers(self.project, candidates)
        )
        disabled = self.disabled_adapters.get((self.demo, self.project), set())
        matches = []
        for row in devices:
            reported = evidence.get(row["id"], "")
            needs_profile = profile_ids is None or row["id"] in profile_ids
            if not needs_profile and (
                self.demo
                or not reported
                or reported == "generic"
                or reported in disabled
            ):
                continue
            match = adapters.identify(row, reported, disabled, self.demo)
            if needs_profile:
                matches.append(match)
            if not self.demo and row["https"] and match["source"] == "reported":
                row["adapter"] = match["key"]
        snapshot = dict(
            demo=self.demo,
            project=self.project,
            projects=self.db.projects(),
            devices=devices,
        )
        return snapshot, matches

    def _adapters(self, p, change):
        fields = {"project", "demo"}
        if change:
            fields.update(("key", "enabled"))
        if (
            not isinstance(p, dict)
            or set(p) != fields
            or type(p["project"]) is not int
            or p["project"] != self.project
            or p["demo"] is not self.demo
        ):
            raise ValueError("项目或运行模式已改变，请重新读取品牌规则")
        disabled = self.disabled_adapters.setdefault((self.demo, self.project), set())
        if change:
            if (
                p["key"] not in ("hikvision", "dahua", "uniview")
                or type(p["enabled"]) is not bool
            ):
                raise ValueError("请选择有效的品牌规则和开关状态")
            if p["enabled"]:
                disabled.discard(p["key"])
            else:
                disabled.add(p["key"])
            self.acceptance.clear()
        snapshot, matches = self._inventory_profiles(self.db.devices(self.project))
        result = dict(
            project=self.project,
            demo=self.demo,
            profiles=adapters.profiles(disabled),
            rows=matches,
        )
        if change:
            result["snapshot"] = snapshot
        return result

    def _selection(self, ids, devices=None):
        if (
            not isinstance(ids, list)
            or not ids
            or any(type(k) is not int or not 0 < k < 2**63 for k in ids)
            or len(ids) != len(set(ids))
        ):
            raise ValueError("请重新选择本项目中的设备")
        if devices is None:
            devices = self.db.devices(
                self.project, ids=ids if len(ids) <= 100 else None
            )
        by_id = {row["id"]: row for row in devices}
        try:
            return [by_id[k] for k in ids]
        except KeyError:
            raise ValueError("请重新选择本项目中的设备") from None

    def _confirm_context(self, p, fields):
        if (
            not isinstance(p, dict)
            or set(p) != {"demo", "project", "confirmed"} | fields
            or p["demo"] is not self.demo
            or p["confirmed"] is not True
            or type(p["project"]) is not int
            or p["project"] != self.project
        ):
            raise ValueError("项目或操作范围已改变，请重新确认")

    def _discover(self, p):
        fields = {"ip", "prefix", "mode"}
        if isinstance(p, dict) and isinstance(p.get("ranges"), list):
            fields.add("ranges")
        self._confirm_context(p, fields)
        if p["mode"] not in ("hello", "probe"):
            raise ValueError("请选择设备发现方式")
        if not self.demo:
            return onvif.discover(p["ip"], p["prefix"], p["mode"], p.get("ranges"))
        if p["ip"] not in ("192.0.2.1", "198.51.100.1") or p["prefix"] != 24:
            raise ValueError("请重新选择演示网卡")
        accepts = onvif.discovery_filter(p["ip"], p["prefix"], p.get("ranges"))
        prefix = p["ip"].rsplit(".", 1)[0]
        return [
            dict(ip=f"{prefix}.{host}", https=tls, port=443 if tls else 80)
            for host, tls in [(11, False), (150, True), (151, False)]
            if accepts(f"{prefix}.{host}")
        ]

    def _refresh(self, p, notify):
        self._confirm_context(p, {"targets"})
        targets = p["targets"]
        if not isinstance(targets, list) or not 1 <= len(targets) <= 100:
            raise ValueError("每轮监测需要 1 至 100 台设备")
        if any(
            not isinstance(t, dict) or set(t) != {"id", "ip", "port", "https"}
            for t in targets
        ):
            raise ValueError("设备名单格式错误，请重新选择")
        rows = self._selection([t["id"] for t in targets])
        for row, target in zip(rows, targets):
            if any(
                type(v) is not type(row[k]) or v != row[k] for k, v in target.items()
            ):
                raise ValueError("设备连接参数已变化，监测已停止，请重新确认名单")
        self._check(rows, notify, periodic=True)

    def _regroup(self, p):
        self._confirm_context(p, {"source", "destination", "count"})
        source = p["source"]
        if not isinstance(source, str) or not isinstance(p["destination"], str):
            raise ValueError("请核对分组名称")
        dest = p["destination"].strip()
        if source == dest:
            raise ValueError("请选择不同的目标分组")
        members = [r for r in self.db.devices(self.project) if r["group"] == source]
        if not members or type(p["count"]) is not int or len(members) != p["count"]:
            raise ValueError("分组成员数量已改变，请重新确认")
        self.db.save(self.project, [dict(id=r["id"], group=dest) for r in members])

    def _check(self, rows, notify, *, periodic=False):
        if len(rows) > 100:
            raise ValueError("每次最多检查 100 台，请分批选择")
        results = []
        if self.demo:
            for row in rows:
                time.sleep(0.024)
                item = sample_result(row)
                if item["status"] == "unknown":
                    item.update(status="online", detail="模拟 · 读取成功")
                if periodic and (len(results) == 0 or row["id"] % 8 == 0):
                    # Simulate a recoverable outage on each demo cycle.
                    if row["status"] == "online":
                        item.update(status="offline", detail="模拟 · 连接超时")
                    else:
                        item.update(status="online", detail="模拟 · 连接恢复")
                results.append(item)
                notify(dict(done=len(results), total=len(rows), name=row["name"]))
        else:
            with ThreadPoolExecutor(max_workers=4) as pool:
                pending = {pool.submit(onvif.read_device, r): r for r in rows}
                for job in as_completed(pending):
                    results.append(job.result())
                    notify(
                        dict(
                            done=len(results),
                            total=len(rows),
                            name=pending[job]["name"],
                        )
                    )
        if periodic:
            for item in results:
                item["detail"] = "定时监测 · " + item["detail"]
        self.db.record(self.project, results)

    def _login(self, p):
        required = {"project", "device", "ip", "port", "https", "demo", "confirmed"}
        if not self.demo:
            required.update(("username", "password"))
        if (
            not isinstance(p, dict)
            or set(p) != required
            or p["confirmed"] is not True
            or p["demo"] is not self.demo
            or type(p["project"]) is not int
            or p["project"] != self.project
        ):
            raise ValueError("授权目标与当前项目不一致，请重新确认")
        row = self._selection([p["device"]])[0]
        if any(
            type(p[k]) is not type(row[k]) or p[k] != row[k]
            for k in ("ip", "port", "https")
        ):
            raise ValueError("连接参数已改变，请重新核对设备地址和端口")
        if self.demo:
            result = dict(
                id=row["id"],
                status="online",
                detail="模拟登录读取成功 · 未连接现场设备",
                model=row["model"] or "CQ-B420",
                firmware=row["firmware"] or "V2.0.3",
                serial=row["serial"] or f"DEMO-{row['id']:06}",
            )
        else:
            if not row["https"]:
                raise ValueError("登录读取仅支持 HTTPS，请先核对设备服务设置")
            if not isinstance(p["username"], str) or not isinstance(p["password"], str):
                raise ValueError("请输入单次授权的账号和密码")
            result = onvif.read_device(
                row, username=p["username"], password=p["password"]
            )
        self.db.record(self.project, [result])

    def _configure(self, p, apply):
        fields = {"device", "ip", "port", "https", "kind", "value"}
        if apply:
            fields.add("ticket")
        if not self.demo:
            fields.update(("username", "password"))
        try:
            self._confirm_context(p, fields)
            row = self._selection([p["device"]])[0]
        except ValueError:
            return config_result("failed", "项目、授权或名单无效，请重新预检")
        if any(
            type(p[k]) is not type(row[k]) or p[k] != row[k]
            for k in ("ip", "port", "https")
        ):
            return config_result("failed", "连接参数已变更，请重新预检")
        return self.config.run(row, p, apply)

    def _network(self, p, apply):
        fields = {"device", "ip", "port", "https", "next", "prefix"}
        if apply:
            fields.update(("ticket", "reserved"))
        if not self.demo:
            fields.update(("username", "password"))
        try:
            self._confirm_context(p, fields)
            row = self._selection([p["device"]])[0]
        except ValueError:
            self.network.clear()
            return config_result("failed", "项目、设备或授权已改变，请重新预检")
        outcome = self.network.run(row, p, apply, self.db)
        if outcome["status"] == "verified":
            self.config.clear()
            outcome["snapshot"] = self.snapshot()
        return outcome

    def _backup(self, p, verify):
        if self.demo:
            raise ValueError("演示模式不访问正式项目库或备份文件")
        self._confirm_context(p, {"path"})
        if not isinstance(p["path"], str) or not p["path"]:
            raise ValueError("请选择独立的项目库备份文件")
        path = Path(p["path"])
        if (
            not path.is_absolute()
            or path.suffix.lower() != ".sqlite3"
            or path.resolve() == self.path.resolve()
            or (path.exists() and self.path.exists() and path.samefile(self.path))
        ):
            raise ValueError("请选择独立的 .sqlite3 备份文件，不能使用当前项目库")
        if verify:
            from core.backup import verify_backup

            return verify_backup(path)
        return self.db.backup(path)

    def _storage(self, p, export):
        if not export:
            self.storage_preview = None
        fields = {"project", "demo"}
        fields.update(
            {"token", "path"}
            if export
            else {"ids", "days", "margin", "diskTB", "groups"}
        )
        if (
            not isinstance(p, dict)
            or set(p) != fields
            or p["demo"] is not self.demo
            or type(p["project"]) is not int
            or p["project"] != self.project
        ):
            raise ValueError("项目、模式或容量参数已改变，请重新估算")
        devices = self.db.devices(self.project)
        groups = [(row["id"], row["group"]) for row in devices]
        if export:
            if (
                not self.storage_preview
                or p["token"] != self.storage_preview[0]["token"]
                or groups != self.storage_preview[1]
            ):
                raise ValueError("设备名单或参数已改变，请重新估算")
            if not isinstance(p["path"], str) or not p["path"]:
                raise ValueError("请选择 Excel 文件")
            from core.storage_report import write_storage

            report = self.storage_preview[0]
            write_storage(p["path"], report)
            return report["count"]

        rows = self._selection(p["ids"], devices)
        params = {k: p[k] for k in ("days", "margin", "diskTB", "groups")}
        report = storage.calculate(rows, params)
        project = next(x["name"] for x in self.db.projects() if x["id"] == self.project)
        report.update(
            project=self.project,
            demo=self.demo,
            projectName=project,
            whole=len(rows) == len(devices),
            generated=time.strftime("%Y-%m-%d %H:%M:%S"),
            token=secrets.token_hex(16),
        )
        self.storage_preview = report, groups
        return report

    def _delivery(self, p, export):
        if not isinstance(p, dict):
            raise ValueError("请重新选择验收范围")
        fields = (
            {"project", "demo", "token", "path"}
            if export
            else {"project", "demo", "ids", "baseline"}
        )
        if not export and p.get("baseline") == "file":
            fields.add("path")
        if (
            set(p) != fields
            or p["demo"] is not self.demo
            or type(p["project"]) is not int
            or p["project"] != self.project
        ):
            raise ValueError("项目、运行模式或报告参数无效，请重新生成预览")
        if export:
            return self.acceptance.export(self.snapshot(), p)
        devices = self.db.devices(self.project)
        selected = self._selection(p["ids"], devices)
        snapshot, matches = self._inventory_profiles(devices, profile_ids=set(p["ids"]))
        report = self.acceptance.analyze(snapshot, selected, p, example_devices)
        by_id = {match["id"]: match for match in matches}
        for row in report["rows"]:
            match = by_id[row["id"]]
            row.update(
                brand=match["brand"], brandSource=adapters.SOURCES[match["source"]]
            )
        return report

    def handle(self, action, p, notify=lambda event: None):
        db, project = self.db, self.project
        if action in ("backup", "verifyBackup"):
            return self._backup(p, action == "verifyBackup")
        if action in ("storage", "storageExport"):
            return self._storage(p, action == "storageExport")
        if action in ("adapters", "setAdapter"):
            return self._adapters(p, action == "setAdapter")
        if action in ("acceptance", "acceptanceExport"):
            return self._delivery(p, action == "acceptanceExport")
        if action in (
            "project",
            "demo",
            "save",
            "remove",
            "group",
            "regroup",
            "refresh",
            "check",
            "login",
            "networkApply",
            "configApply",
        ) or (action == "state" and "project" in p):
            self.acceptance.clear()
            self.storage_preview = None
        if action in ("networkInspect", "networkApply"):
            return self._network(p, action == "networkApply")
        if action in ("configApply", "plan"):
            self.network.clear()
        if action in ("configInspect", "configApply"):
            return self._configure(p, action == "configApply")
        if action in ("project", "save", "remove", "demo") or (
            action == "state" and "project" in p
        ):
            self.config.clear()
            self.network.clear()
        if action == "state":
            if "project" in p:
                db.require_project(p["project"])
                self.project = p["project"]
                if not self.demo:
                    self.local_project = self.project
        elif action == "demo":
            if type(p.get("enabled")) is not bool:
                raise ValueError("请选择运行模式")
            if p["enabled"] != self.demo:
                self._switch(p["enabled"])
        elif action == "project":
            self.project = db.create_project(p["name"])
            if not self.demo:
                self.local_project = self.project
        elif action == "discover":
            return self._discover(p)
        elif action == "regroup":
            self._regroup(p)
        elif action == "refresh":
            self._refresh(p, notify)
        elif action == "login":
            self._login(p)
        elif action == "history":
            return db.history(project)
        elif action == "save":
            if len(p["rows"]) > 1000:
                raise ValueError("单次最多保存 1000 台")
            db.save(project, p["rows"])
        elif action == "import":
            return reports.read_rows(p["path"])
        elif action in ("export", "template"):
            rows = self._selection(p.get("ids")) if action == "export" else []
            name = next(r["name"] for r in db.projects() if r["id"] == project)
            reports.write_rows(p["path"], rows, name, self.demo)
            return len(rows)
        elif action == "listen":
            if self.demo:
                return [dict(ip="192.0.2.150", https=False, port=80)]
            if p.get("confirmed") is not True:
                raise ValueError("请确认在可信网络接收设备公告")
            return onvif.announcements()
        elif action in ("remove", "group", "check", "plan"):
            devices = db.devices(project) if action == "plan" else None
            rows = self._selection(p.get("ids"), devices)
            if action == "remove":
                db.remove(project, p["ids"])
            elif action == "group":
                db.save(project, [dict(id=r["id"], group=p["group"]) for r in rows])
            elif action == "plan":
                return address_plan(devices, rows, p["start"], p["prefix"])
            else:
                if p.get("confirmed") is not True:
                    raise ValueError("请先确认检查名单")
                self._check(rows, notify)
        else:
            raise ValueError("不支持此操作")
        return self.snapshot()


def serve(app, source, output):
    def send(**response):
        print(
            json.dumps(dict(id=key, **response), ensure_ascii=False),
            file=output,
            flush=True,
        )

    for line in source:
        key = None
        try:
            msg = json.loads(line)
            key = msg["id"]
            if msg.get("action") == "login":
                # Never echo an exception containing device-supplied or credential text.
                try:
                    data = app.handle("login", msg["payload"])
                except ValueError:
                    send(
                        ok=False,
                        error="单次授权请求无效，请核对项目、设备连接参数及账号输入",
                    )
                else:
                    send(ok=True, data=data)
                continue
            data = app.handle(
                msg["action"], msg["payload"], lambda event: send(progress=event)
            )
            send(ok=True, data=data)
        except ValueError as exc:
            send(ok=False, error=str(exc))
        except (KeyError, TypeError, AttributeError):
            send(ok=False, error="请求数据格式错误")
        except (OSError, sqlite3.Error) as exc:
            send(
                ok=False,
                error=f"系统操作失败，请检查文件、网络或目录权限（{type(exc).__name__}）",
            )
        finally:
            # Drop references before blocking on the next input line.
            line = msg = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    instance = Engine(args.db, args.demo)
    try:
        serve(instance, sys.stdin, sys.stdout)
    finally:
        instance.close()

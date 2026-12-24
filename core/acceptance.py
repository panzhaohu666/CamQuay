"""Offline delivery review of a bounded inventory snapshot, with optional baseline."""

import secrets
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from . import reports

STAMP = "%Y-%m-%d %H:%M:%S"


def assess(row, now, duplicate):
    """Check evidence age and inventory quality independently of baseline drift."""
    reasons, advice = [], []

    def flag(reason, action):
        reasons.append(reason)
        advice.append(action)

    status = row["status"]
    issue = status in ("offline", "error")
    if status == "offline":
        flag("最近检查离线", "核实供电、网络和设备地址后重新检查")
    elif status == "error":
        flag("最近检查异常", "查看检查记录并核对服务、证书及授权")
    if status == "unknown" or not row["checked"]:
        flag("缺少检查记录", "在设备台账中执行授权范围内的检查")
    else:
        try:
            age = now - datetime.strptime(row["checked"], STAMP)
        except ValueError:
            flag("检查时间无效", "请重新检查设备")
        else:
            if age < timedelta():
                flag("检查时间晚于本机时间", "核对电脑时间后重新检查")
            elif age > timedelta(hours=24):
                flag("检查已超过 24 小时", "交付前重新检查设备")
    missing = [reports.FIELDS[k] for k in ("model", "serial", "firmware") if not row[k]]
    if missing:
        flag("缺少" + "、".join(missing), "核对铭牌或通过登录读取补全台账")
    if duplicate:
        flag("项目内序列号重复", "核实设备身份及重复记录")
    return dict(
        health="issue" if issue else "review" if reasons else "ok",
        reasons=reasons,
        advice=advice,
    )


def _serials(rows):
    return Counter(row["serial"] for row in rows if row["serial"])


def _match(row, counts, old_counts, by_serial, by_ip):
    """An IP match may not supersede a serial match anywhere in the project."""
    serial = row["serial"]
    if counts[serial] > 1 or old_counts[serial] > 1:
        return "ambiguous", None
    if serial and serial in by_serial:
        return "same", by_serial[serial]
    prior = by_ip.get(row["ip"])
    if prior is None:
        return "unmatched", None
    old_serial = prior["serial"]
    if old_serial and (serial or counts[old_serial] or old_counts[old_serial] > 1):
        return "ambiguous", None
    return "same", prior


def _display(value):
    if type(value) is bool:
        return "是" if value else "否"
    return str(value)


def review(snapshot, selected, mode, baseline, project):
    devices = snapshot["devices"]
    now = datetime.now().replace(microsecond=0)
    counts = _serials(devices)
    old_counts = _serials(baseline)
    by_serial = {r["serial"]: r for r in baseline if r["serial"]}
    by_ip = {r["ip"]: r for r in baseline}
    whole = len(selected) == len(devices)
    accounted = set()
    rows, differences = [], []
    for row in selected:
        assessment = assess(row, now, counts[row["serial"]] > 1)
        comparison, prior = (
            ("none", None)
            if mode == "none"
            else _match(row, counts, old_counts, by_serial, by_ip)
        )
        if comparison == "ambiguous":
            accounted.add(row["ip"])
        if prior is not None:
            accounted.add(prior["ip"])
            for key in reports.EDITABLE:
                if prior[key] != row[key]:
                    comparison = "changed"
                    differences.append(
                        dict(
                            name=row["name"],
                            ip=row["ip"],
                            field=reports.FIELDS[key],
                            before=_display(prior[key]),
                            after=_display(row[key]),
                        )
                    )
        item = {k: row[k] for k in ("id", *reports.EDITABLE, "status", "checked")}
        rows.append(dict(item, comparison=comparison, **assessment))
    # A serial match can move onto a different device's former IP. Count
    # baseline identities, not just the set of addresses currently in use.
    missing = [
        dict(name=r["name"], ip=r["ip"])
        for r in baseline
        if whole and r["ip"] not in accounted and not counts[r["serial"]]
    ]
    return dict(
        token=secrets.token_hex(16),
        project=snapshot["project"],
        projectName=project,
        demo=snapshot["demo"],
        generated=now.strftime(STAMP),
        baseline=mode,
        whole=whole,
        rows=rows,
        differences=differences,
        missing=missing,
    )


class Acceptance:
    """Keep only the last reviewed result. Never trust report contents from WebView."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.report = self.inventory = self.source = None

    def analyze(self, snapshot, selected, p, samples):
        project = next(
            r["name"] for r in snapshot["projects"] if r["id"] == snapshot["project"]
        )
        mode = p["baseline"]
        source = None
        if mode == "none":
            baseline = []
        elif mode == "demo" and snapshot["demo"]:
            # Independent sample, with intentional changes for the comparison view.
            baseline = [dict(r, port=80, https=False) for r in samples()]
            baseline[0].update(name="东门原入口", firmware="V1.9")
            baseline[1].update(https=True, port=443)
            baseline[2].update(group="原车库分区")
            baseline[-1].update(name="旧库门", ip="192.0.2.220", serial="DEMO-OLD")
        elif mode == "file" and isinstance(p.get("path"), str) and p["path"]:
            source = Path(p["path"]).resolve()
            baseline = reports.read_rows(source, baseline=(project, snapshot["demo"]))
        else:
            raise ValueError("请选择有效基准。示例基准仅在演示模式中可用")
        result = review(snapshot, selected, mode, baseline, project)
        self.report, self.inventory, self.source = result, snapshot["devices"], source
        return result

    def export(self, snapshot, p):
        from .acceptance_report import write_acceptance

        report = self.report
        if (
            not report
            or p["token"] != report["token"]
            or report["project"] != snapshot["project"]
            or report["demo"] is not snapshot["demo"]
            or self.inventory != snapshot["devices"]
        ):
            raise ValueError("验收范围或台账已变化，请重新生成验收预览")
        if not isinstance(p["path"], str) or not p["path"]:
            raise ValueError("请选择 Excel 文件")
        path = Path(p["path"])
        if self.source and (
            self.source == path.resolve()
            or (self.source.exists() and path.exists() and self.source.samefile(path))
        ):
            raise ValueError("验收报告不能覆盖本次对比的基准文件，请另选文件名")
        write_acceptance(path, report)
        return len(report["rows"])

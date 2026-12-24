"""Offline recording estimates for the confirmed selection, using decimal units."""

from collections import Counter

GB = 10**9
TB = 10**12
BYTES_PER_KBPS_HOUR = 1000 * 3600 // 8


def _integer(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label}须为 {low}–{high} 的整数")
    return value


def _counts(rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("请至少选择一台设备")
    seen = set()
    counts = Counter()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("group"), str):
            raise ValueError("设备分组无效，请重新选择")
        key = row.get("id")
        if type(key) is not int or key < 1 or key in seen:
            raise ValueError("设备编号无效或重复，请重新选择")
        seen.add(key)
        counts[row["group"]] += 1
    return counts


def calculate(rows, params):
    """Validate one assumption per selected group and return a JSON-ready estimate."""
    if not isinstance(params, dict) or set(params) != {
        "days",
        "margin",
        "diskTB",
        "groups",
    }:
        raise ValueError("请核对容量估算参数")
    days = _integer(params["days"], "留存天数", 1, 365)
    margin = _integer(params["margin"], "余量百分比", 0, 50)
    disk = _integer(params["diskTB"], "单盘标称容量（TB）", 1, 100)

    counts = _counts(rows)
    groups = params["groups"]
    if not isinstance(groups, list) or len(groups) != len(counts):
        raise ValueError("请为选中的每个分组填写一行参数")
    details = []
    total_bytes = total_streams = 0
    for group in groups:
        if not isinstance(group, dict) or set(group) != {
            "group",
            "count",
            "channels",
            "kbps",
            "hours",
        }:
            raise ValueError("分组参数格式无效，请重新估算")
        name, count = group["group"], group["count"]
        if (
            not isinstance(name, str)
            or type(count) is not int
            or counts.pop(name, None) != count
        ):
            raise ValueError("分组名称或设备数量不符，请重新选择")
        channels = _integer(group["channels"], "每台通道数", 1, 64)
        kbps = _integer(group["kbps"], "单路平均码率（kbps）", 64, 65536)
        hours = _integer(group["hours"], "每日录像小时数", 1, 24)
        streams = count * channels
        daily = streams * kbps * hours * BYTES_PER_KBPS_HOUR
        details.append(
            dict(group, streams=streams, dailyGB=daily / GB, rawTB=daily * days / TB)
        )
        total_streams += streams
        total_bytes += daily

    # Keep the percentage denominator until after the ceiling. Even 90 * 1.1
    # would otherwise make a 99 TB requirement appear to need a second disk.
    raw = total_bytes * days
    required = raw * (100 + margin)
    capacity = disk * TB * 100
    return dict(
        days=days,
        margin=margin,
        diskTB=disk,
        groups=details,
        count=len(rows),
        streams=total_streams,
        dailyGB=total_bytes / GB,
        rawTB=raw / TB,
        requiredTB=required / (100 * TB),
        disks=(required + capacity - 1) // capacity,
    )

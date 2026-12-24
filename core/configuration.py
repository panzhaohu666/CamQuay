"""One-device ONVIF preflight, conditional write and readback. No credentials on disk."""

import http.client
import re
import secrets
import ssl
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote, unquote
from xml.etree import ElementTree as ET

from defusedxml import ElementTree as safe_xml
from defusedxml.common import DefusedXmlException

from . import media_config, onvif

D = f"{{{onvif.NS}}}"
T = "{http://www.onvif.org/ver10/schema}"
NAME = "onvif://www.onvif.org/name/"


class Rejected(ValueError):
    """Only messages authored by this module may be shown to the operator."""


def _element(tag, value):
    element = ET.Element(tag)
    element.text = str(value)
    return element


def _one(parent, tag):
    nodes = parent.findall(tag)
    if len(nodes) != 1:
        raise Rejected("设备返回的配置字段缺失或重复，无法确认目标")
    return nodes[0]


def _text(parent, tag):
    node = _one(parent, tag)
    if len(node) or not node.text or not node.text.isprintable():
        raise Rejected("设备返回的配置字段无效")
    return node.text


def _soap(row, auth, operation, children, *, check_peer=None):
    media = operation in {
        "GetOSDs",
        "SetOSD",
        "GetVideoEncoderConfigurations",
        "SetVideoEncoderConfiguration",
    }
    namespace = media_config.MEDIA if media else onvif.NS
    path = "/onvif/media_service" if media else "/onvif/device_service"
    action = ET.Element(f"{{{namespace}}}{operation}")
    action.extend(children)
    header = onvif._security_header(*auth)
    envelope = (
        f'<s:Envelope xmlns:s="{onvif.SOAP}">{header}<s:Body>'
        f"{ET.tostring(action, encoding='unicode')}</s:Body></s:Envelope>"
    ).encode()
    connection = http.client.HTTPSConnection(row["ip"], row["port"], timeout=5)
    try:
        if check_peer is not None:
            # Verify the peer on this connection before sending a UsernameToken.
            connection.connect()
            check_peer(connection.sock)
        connection.request(
            "POST",
            path,
            envelope,
            {
                "Content-Type": f'application/soap+xml; charset=utf-8; action="{namespace}/{operation}"',
                "Connection": "close",
            },
        )
        with connection.getresponse() as response:
            if response.status in (401, 403):
                raise Rejected("配置授权被拒绝，请核对账号和权限")
            if response.status not in (200, 400, 500):
                raise Rejected(
                    f"HTTP {response.status} · 服务不可用或发生跳转，未跟随跳转"
                )
            raw = response.read(onvif.LIMIT + 1)
            if len(raw) > onvif.LIMIT:
                raise Rejected("配置响应超过 256 KiB")
            root = safe_xml.fromstring(raw, forbid_dtd=True)
            if root.tag != f"{{{onvif.SOAP}}}Envelope":
                raise Rejected("未返回 SOAP 1.2 响应")
            body = _one(root, f"{{{onvif.SOAP}}}Body")
            fault = body.find(f"{{{onvif.SOAP}}}Fault")
            if fault is not None:
                raise Rejected(onvif._fault_detail(fault))
            if (
                response.status != 200
                or len(body) != 1
                or body[0].tag != action.tag + "Response"
            ):
                raise Rejected("未收到与本次配置对应的响应")
            return body[0]
    finally:
        connection.close()


def _read_name(call):
    reply = call("GetScopes", [])
    scopes = []
    names = []
    for node in reply:
        if node.tag != D + "Scopes":
            raise Rejected("名称范围包含无法识别的字段")
        mode = _text(node, T + "ScopeDef")
        uri = _text(node, T + "ScopeItem")
        if mode not in ("Fixed", "Configurable") or not uri.strip():
            raise Rejected("无法确认设备名称范围")
        if uri.startswith(NAME):
            if mode != "Configurable":
                raise Rejected("该设备的名称是固定值，不能更改")
            names.append(unquote(uri[len(NAME) :], errors="strict"))
        if mode == "Configurable":
            scopes.append(uri)
    if (
        len(names) != 1
        or not names[0].strip()
        or not names[0].isprintable()
        or len(names[0]) > 256
    ):
        raise Rejected("需要且仅支持一个可配置的 ONVIF 名称")
    return names[0], tuple(sorted(scopes))


def _read_clock(call):
    state = _one(call("GetSystemDateAndTime", []), D + "SystemDateAndTime")
    if _text(state, T + "DateTimeType") != "Manual":
        raise Rejected("设备未使用手动时间，已保留原有 NTP 设置")
    daylight = _text(state, T + "DaylightSavings")
    if daylight not in ("true", "false", "1", "0"):
        raise Rejected("无法确认夏令时设置")
    zone = _text(_one(state, T + "TimeZone"), T + "TZ")
    utc = _one(state, T + "UTCDateTime")
    date = _one(utc, T + "Date")
    clock = _one(utc, T + "Time")
    stamp = datetime(
        *(int(_text(date, T + k)) for k in ("Year", "Month", "Day")),
        *(int(_text(clock, T + k)) for k in ("Hour", "Minute", "Second")),
        tzinfo=timezone.utc,
    )
    return stamp, (daylight, zone)


def _write_clock(call, state):
    daylight, zone = state
    tz = ET.Element(D + "TimeZone")
    tz.append(_element(T + "TZ", zone))
    instant = datetime.now(timezone.utc)
    utc = ET.Element(D + "UTCDateTime")
    for tag, parts in (
        ("Time", ("Hour", "Minute", "Second")),
        ("Date", ("Year", "Month", "Day")),
    ):
        group = ET.SubElement(utc, T + tag)
        for field in parts:
            group.append(_element(T + field, getattr(instant, field.lower())))
    call(
        "SetSystemDateAndTime",
        [
            _element(D + "DateTimeType", "Manual"),
            _element(D + "DaylightSavings", daylight),
            tz,
            utc,
        ],
    )


@dataclass(frozen=True)
class Reading:
    display: str
    state: object
    signature: object
    matched: bool


def _read(call, kind, goal):
    if kind == "name":
        value, scopes = _read_name(call)
        return Reading(value, scopes, scopes, value == goal)
    if kind == "time":
        stamp, settings = _read_clock(call)
        drift = abs((datetime.now(timezone.utc) - stamp).total_seconds())
        return Reading(
            stamp.strftime("%Y-%m-%d %H:%M:%S UTC"), settings, settings, drift <= 5
        )
    value, state = media_config.inspect_media(call, kind)
    if len(value) > 256:
        raise Rejected("设备当前字段过长，无法核对")
    return Reading(value, state, media_config.fingerprint(state), value == goal)


def _write(call, kind, state, goal):
    if kind == "name":
        new = NAME + quote(goal, safe="")
        call(
            "SetScopes",
            [
                _element(D + "Scopes", new if uri.startswith(NAME) else uri)
                for uri in state
            ],
        )
    elif kind == "time":
        _write_clock(call, state)
    else:
        return media_config.write_media(call, kind, state, goal)


def _validate(row, kind, value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or onvif.INVALID.search(value)
        or any(unicodedata.category(c) in {"Cf", "Zl", "Zp"} for c in value)
    ):
        raise Rejected("请核对配置值")
    if kind == "name" and value == row["name"] and len(value) <= 80:
        return
    if kind == "time" and value == "utc":
        return
    if kind == "osd" and len(value) <= 64:
        return
    if (
        kind == "bitrate"
        and re.fullmatch("[1-9][0-9]{1,4}", value)
        and 64 <= int(value) <= 65536
    ):
        return
    raise Rejected("配置值无效或设备名称与台账不符")


def result(status, detail, before="", after="", **extra):
    return dict(status=status, detail=detail, before=before, after=after, **extra)


class Configurator:
    def __init__(self):
        self.tickets = {}
        self.samples = {}

    def clear(self):
        self.tickets.clear()

    def run(self, row, p, apply):
        kind, goal = p["kind"], p["value"]
        ticket = p.get("ticket")
        previous = (
            self.tickets.pop(ticket, None)
            if apply and isinstance(ticket, str)
            else None
        )
        before = ""
        attempted = False
        try:
            _validate(row, kind, goal)
            scope = (
                p["demo"],
                p["project"],
                row["id"],
                row["ip"],
                row["port"],
                row["https"],
                kind,
            )
            now = time.monotonic()
            self.tickets = {
                t: v for t, v in self.tickets.items() if v[0] > now and v[1] != scope
            }
            if apply and (
                not previous or previous[0] <= now or previous[1:3] != (scope, goal)
            ):
                raise Rejected("预检已失效或配置范围发生变化，请重新预检")
            auth = () if p["demo"] else (p["username"], p["password"])
            if not p["demo"] and (
                not row["https"] or not all(isinstance(v, str) and v for v in auth)
            ):
                raise Rejected("正式配置需 HTTPS 和单台授权")

            def call(op, children):
                return _soap(row, auth, op, children)

            desired = "本机 UTC（误差 ≤ 5 秒）" if kind == "time" else goal

            def read():
                if p["demo"]:
                    initial = {
                        "name": f"IPC-{row['id']:03d}",
                        "osd": "Camera",
                        "bitrate": "2048",
                        "time": "本机时间 - 60 秒",
                    }
                    value = self.samples.get(scope, initial[kind])
                    return Reading(value, None, value, value == desired)
                data = _read(call, kind, goal)
                if any(
                    v.strip()
                    and (
                        data.display == v.strip()
                        or len(v.strip()) >= 4
                        and v.strip() in data.display
                    )
                    for v in auth
                ):
                    raise Rejected("配置含疑似敏感信息，已停止")
                return data

            current = read()
            before = current.display
            if current.matched:
                return result("unchanged", "当前值已符合要求，未写入", before, before)
            if not apply:
                if len(self.tickets) >= 20:
                    self.tickets.pop(next(iter(self.tickets)))
                token = secrets.token_hex(16)
                self.tickets[token] = (
                    time.monotonic() + 300,
                    scope,
                    goal,
                    current.signature,
                )
                return result(
                    "ready", "已读取当前值，待确认", before, desired, ticket=token
                )
            if current.signature != previous[3] or previous[0] <= time.monotonic():
                raise Rejected("现场配置已变化或预检过期，未写入，请重新预检")
            attempted = True
            if p["demo"]:
                self.samples[scope] = desired
            else:
                expected = _write(call, kind, current.state, goal)
            checked = read()
            matches = checked.matched
            if not p["demo"]:
                if kind == "time":
                    matches &= current.state == checked.state
                elif kind == "name":
                    matches &= [x for x in current.state if not x.startswith(NAME)] == [
                        x for x in checked.state if not x.startswith(NAME)
                    ]
                else:
                    matches &= expected == checked.signature
            if not matches:
                return result(
                    "uncertain", "回读与计划不一致，请人工核对", before, checked.display
                )
            return result(
                "verified",
                "模拟回读一致" if p["demo"] else "写入后已回读验证",
                before,
                checked.display,
            )
        except Rejected as exc:
            reason = str(exc)
        except ssl.SSLCertVerificationError:
            reason = "HTTPS 证书验证失败，请检查信任链和地址"
        except (OSError, http.client.HTTPException):
            reason = "连接中断或超时，请核对网络与设备"
        except (
            ValueError,
            ET.ParseError,
            DefusedXmlException,
            LookupError,
            OverflowError,
            RecursionError,
        ):
            reason = "设备配置不唯一、格式无效或不支持此配置项"
        if attempted:
            return result("uncertain", reason + "，写入结果未确认，请人工核对", before)
        return result("failed", reason, before)

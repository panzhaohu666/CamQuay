"""One static IPv4 change per confirmation. Never search for a device at other addresses."""

import http.client
import ipaddress
import secrets
import sqlite3
import ssl
import time
from dataclasses import dataclass, replace
from xml.etree import ElementTree as ET

from defusedxml.common import DefusedXmlException

from .configuration import Rejected, _soap, result
from .network_config import (
    InterfaceState,
    inspect_interface,
    ipv4_gateways,
    write_interface,
)


@dataclass(frozen=True)
class Plan:
    ticket: str
    expires: float
    target: tuple
    interface: InterfaceState
    gateways: tuple[str, ...]
    certificate: bytes | None


def _target(row, p):
    if any(
        type(p[k]) is not type(row[k]) or p[k] != row[k]
        for k in ("ip", "port", "https")
    ):
        raise Rejected("连接参数已变化，请重新核对台账")
    prefix = p["prefix"]
    if (
        type(prefix) is not int
        or not 8 <= prefix <= 30
        or not isinstance(p["next"], str)
    ):
        raise Rejected("请核对目标 IPv4 地址和前缀长度")
    old = ipaddress.IPv4Address(row["ip"])
    new = ipaddress.IPv4Address(p["next"])
    subnet = ipaddress.IPv4Network((old, prefix), strict=False)
    if (
        old == new
        or new not in subnet
        or any(
            ip in (subnet.network_address, subnet.broadcast_address)
            or ip.packed[0] in (0, 127)
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            for ip in (old, new)
        )
    ):
        raise Rejected("仅支持同一子网内两个不同的有效 IPv4 主机地址")
    if not p["demo"] and not row["https"]:
        raise Rejected("网络配置仅支持已登记的 HTTPS 设备")
    return (
        p["demo"],
        p["project"],
        row["id"],
        row["ip"],
        row["port"],
        row["https"],
        p["next"],
        prefix,
    )


def _available(db, project, row, address):
    devices = db.devices(project)
    if any(d["ip"] == address for d in devices):
        raise Rejected("目标地址已被项目内其他设备占用")
    if not any(
        all(d[k] == row[k] for k in ("id", "ip", "port", "https")) for d in devices
    ):
        raise Rejected("台账连接参数已改变，请重新预检")


class NetworkChange:
    def __init__(self):
        self.plan = None

    def clear(self):
        self.plan = None

    def run(self, row, p, apply, db):
        previous = self.plan
        self.clear()
        old = row["ip"]
        address, prefix, demo = p["next"], p["prefix"], p["demo"]
        attempted = False
        try:
            target = _target(row, p)
            if apply and (
                p["reserved"] is not True
                or not previous
                or previous.ticket != p["ticket"]
                or previous.target != target
                or previous.expires <= time.monotonic()
            ):
                raise Rejected("预检已过期、目标变化或尚未确认新地址可用，请重新预检")
            _available(db, p["project"], row, address)
            certificate = previous.certificate if apply else None

            def check_peer(sock):
                nonlocal certificate
                # Default HTTPS checks still apply. Require the same trusted leaf
                # on both addresses before sending credentials on any connection.
                leaf = sock.getpeercert(binary_form=True)
                sans = {
                    ip
                    for kind, ip in sock.getpeercert().get("subjectAltName", ())
                    if kind == "IP Address"
                }
                if not leaf or not {old, address} <= sans:
                    raise Rejected("设备 HTTPS 证书需同时包含新旧两个 IP 地址")
                if certificate is not None and certificate != leaf:
                    raise Rejected("设备证书已变化，未向该连接发送授权信息")
                certificate = leaf

            def call(operation, children):
                if demo:
                    raise AssertionError("network unavailable in demo")

                def authorize(sock):
                    nonlocal attempted
                    check_peer(sock)
                    if operation == "SetNetworkInterfaces":
                        # The final handshake can outlast the preflight ticket.
                        if not apply or previous.expires <= time.monotonic():
                            raise Rejected("预检已过期，未写入，请重新预检")
                        attempted = True

                return _soap(
                    endpoint,
                    (p["username"], p["password"]),
                    operation,
                    children,
                    check_peer=authorize,
                )

            endpoint = row
            if demo:
                state = InterfaceState("demo", "02:00:00:00:00:01", old, prefix)
                gateways = ()
            else:
                state = inspect_interface(call, old, prefix)
                gateways = ipv4_gateways(call)
            if address in gateways:
                raise Rejected("目标地址与设备的默认网关冲突")
            if not apply:
                self.plan = Plan(
                    secrets.token_hex(16),
                    time.monotonic() + 300,
                    target,
                    state,
                    gateways,
                    certificate,
                )
                return result(
                    "ready",
                    "预检通过，请确认新地址已预留且未被占用",
                    old,
                    address,
                    ticket=self.plan.ticket,
                )
            if state != previous.interface or gateways != previous.gateways:
                raise Rejected("网卡或网关与预检不符，未写入")
            _available(db, p["project"], row, address)
            if previous.expires <= time.monotonic():
                raise Rejected("预检已过期，未写入，请重新预检")
            if not demo:
                if write_interface(call, state, address):
                    raise Rejected("设备要求重启，程序未自动重启")
                time.sleep(1)
                endpoint = dict(row, ip=address)
                actual = inspect_interface(call, address, prefix)
                if (
                    actual != replace(state, ip=address)
                    or ipv4_gateways(call) != gateways
                ):
                    raise Rejected("新地址的网卡标识、MAC 或网关与预检不一致")
            try:
                db.change_ip(p["project"], row, address)
            except (sqlite3.Error, ValueError):
                return result(
                    "uncertain",
                    "地址回读一致，但台账更新失败。请人工核对台账，勿重复写入",
                    old,
                    address,
                )
            return result(
                "verified",
                "模拟回读一致，演示台账已更新"
                if demo
                else "新地址回读一致，台账已更新",
                old,
                address,
            )
        except Rejected as exc:
            reason = str(exc)
        except ssl.SSLCertVerificationError:
            reason = "HTTPS 证书验证失败，请核对信任链和设备 IP"
        except (OSError, http.client.HTTPException):
            reason = "网络连接中断或超时"
        except sqlite3.Error:
            reason = "台账读取失败，请核对项目"
        except (
            ValueError,
            ET.ParseError,
            DefusedXmlException,
            LookupError,
            OverflowError,
            RecursionError,
        ):
            reason = "地址、授权或设备网络配置格式无效"
        if attempted:
            return result(
                "uncertain",
                reason + "。台账未更新，请人工核对新旧地址，勿直接重试",
                old,
            )
        return result("failed", reason, old)

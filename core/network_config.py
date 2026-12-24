"""ONVIF Device Management network configuration, independent of transport."""

import re
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address
from xml.etree import ElementTree as ET

from .configuration import D, T, Rejected, _element

INVALID = "设备网络配置不完整或存在歧义，请核对 ONVIF 服务和网络设置"
NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"


@dataclass(frozen=True)
class InterfaceState:
    token: str
    mac: str
    ip: str
    prefix: int


def _children(node, *allowed):
    if (node.text or "").strip() or any(
        child.tag not in allowed
        or (child.tail or "").strip()
        or child.get(NIL, "false") not in ("false", "0")
        for child in node
    ):
        raise Rejected(INVALID)


def _one(node, tag):
    children = node.findall(tag)
    if len(children) != 1:
        raise Rejected(INVALID)
    return children[0]


def _result(call, operation, tag, children=None):
    root = call(operation, [] if children is None else children)
    if not isinstance(root, ET.Element) or root.tag != D + operation + "Response":
        raise Rejected(INVALID)
    _children(root, D + tag)
    if len(root) != 1:
        if operation == "GetNetworkInterfaces":
            raise Rejected("仅支持具有一张网卡的设备，请核对网卡数量")
        raise Rejected(INVALID)
    return root[0]


def _value(node):
    if len(node) or not node.text or not node.text.strip():
        raise Rejected(INVALID)
    return node.text.strip()


def _flag(node):
    value = _value(node)
    if value not in ("true", "false", "1", "0"):
        raise Rejected(INVALID)
    return value in ("true", "1")


def _mac(value):
    if not re.fullmatch(
        r"[0-9a-fA-F]{2}([:-])[0-9a-fA-F]{2}(?:\1[0-9a-fA-F]{2}){4}", value
    ):
        raise Rejected("无法确认设备网卡的 MAC 地址")
    mac = value.replace("-", ":").upper()
    if mac == "00:00:00:00:00:00" or int(mac[:2], 16) & 1:
        raise Rejected("设备未返回有效的单播 MAC 地址")
    return mac


def _ipv4(value):
    try:
        if not isinstance(value, str):
            raise Rejected(INVALID)
        address = IPv4Address(value)
    except ValueError:
        raise Rejected(INVALID) from None
    if address.packed[0] in (0, 127) or address.is_multicast or address.is_reserved:
        raise Rejected(INVALID)
    return str(address)


def inspect_interface(call, ip: str, prefix: int) -> InterfaceState:
    """Choose only one enabled NIC with one manual, non-DHCP IPv4 address."""
    nic = _result(call, "GetNetworkInterfaces", "NetworkInterfaces")
    _children(
        nic,
        *(T + key for key in ("Enabled", "Info", "Link", "IPv4", "IPv6", "Extension")),
    )
    token = nic.get("token", "")
    if (
        not token
        or token != token.strip()
        or not token.isprintable()
        or len(token) > 64
    ):
        raise Rejected(INVALID)
    info = _one(nic, T + "Info")
    _children(info, T + "Name", T + "HwAddress", T + "MTU")
    mac = _mac(_value(_one(info, T + "HwAddress")))
    ipv4 = _one(nic, T + "IPv4")
    _children(ipv4, T + "Enabled", T + "Config")
    if not _flag(_one(nic, T + "Enabled")) or not _flag(_one(ipv4, T + "Enabled")):
        raise Rejected("网卡或 IPv4 未启用")
    config = _one(ipv4, T + "Config")
    # Reject even inactive-looking FromDHCP and LinkLocal fields, since setting
    # Manual replaces the address list and we cannot confirm which address is live.
    _children(config, T + "Manual", T + "DHCP")
    if _flag(_one(config, T + "DHCP")):
        raise Rejected("仅支持静态 IPv4，请先核对 DHCP 设置")
    manual = _one(config, T + "Manual")
    _children(manual, T + "Address", T + "PrefixLength")
    observed = _ipv4(_value(_one(manual, T + "Address")))
    bits = _value(_one(manual, T + "PrefixLength"))
    if (
        observed != ip
        or type(prefix) is not int
        or not 1 <= prefix <= 30
        or bits != str(prefix)
    ):
        raise Rejected("设备实际 IPv4 地址或前缀长度与计划不一致，请重新核对")
    return InterfaceState(token, mac, observed, prefix)


def ipv4_gateways(call) -> tuple[str, ...]:
    """A present, empty NetworkGateway means no gateways. Missing data is an error."""
    gateway = _result(call, "GetNetworkDefaultGateway", "NetworkGateway")
    _children(gateway, T + "IPv4Address", T + "IPv6Address")
    addresses = []
    for child in gateway:
        if child.tag == T + "IPv4Address":
            addresses.append(_ipv4(_value(child)))
        else:
            try:
                IPv6Address(_value(child))
            except ValueError:
                raise Rejected(INVALID) from None
    return tuple(addresses)


def write_interface(call, state: InterfaceState, next_ip: str) -> bool:
    """Send only the writable Manual list and report the device's reboot decision."""
    if not isinstance(state, InterfaceState):
        raise Rejected("请重新读取网卡配置")
    token = _element(D + "InterfaceToken", state.token)
    config = ET.Element(D + "NetworkInterface")
    ipv4 = ET.SubElement(config, T + "IPv4")
    manual = ET.SubElement(ipv4, T + "Manual")
    manual.append(_element(T + "Address", _ipv4(next_ip)))
    manual.append(_element(T + "PrefixLength", state.prefix))
    return _flag(_result(call, "SetNetworkInterfaces", "RebootNeeded", [token, config]))

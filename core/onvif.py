"""Read-only ONVIF device information and opt-in Hello announcements."""

import base64
import hashlib
import http.client
import ipaddress
import re
import secrets
import socket
import ssl
import time
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError
from xml.sax.saxutils import escape

from defusedxml import ElementTree as xml
from defusedxml.common import DefusedXmlException

from .adapters import manufacturer

NS = "http://www.onvif.org/ver10/device/wsdl"
SOAP = "http://www.w3.org/2003/05/soap-envelope"
OASIS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-"
LIMIT = 256 * 1024
INVALID = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\ufffe\uffff]")


def _security_header(username, password):
    if (
        not isinstance(username, str)
        or not username.strip()
        or len(username) > 128
        or not isinstance(password, str)
        or not password
        or len(password) > 256
        or INVALID.search(username)
        or INVALID.search(password)
    ):
        raise ValueError("账号或密码为空、过长或包含无效字符")
    nonce = secrets.token_bytes(20)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # PasswordDigest uses the OASIS UsernameToken Profile 1.0 wire format.
    digest = hashlib.sha1(
        nonce + created.encode("ascii") + password.encode("utf-8")
    ).digest()
    return f"""<s:Header>
<wsse:Security xmlns:wsse="{OASIS}wssecurity-secext-1.0.xsd"
 xmlns:wsu="{OASIS}wssecurity-utility-1.0.xsd" s:mustUnderstand="1">
<wsse:UsernameToken>
<wsse:Username>{escape(username)}</wsse:Username>
<wsse:Password Type="{OASIS}username-token-profile-1.0#PasswordDigest">{base64.b64encode(digest).decode()}</wsse:Password>
<wsse:Nonce EncodingType="{OASIS}soap-message-security-1.0#Base64Binary">{base64.b64encode(nonce).decode()}</wsse:Nonce>
<wsu:Created>{created}</wsu:Created>
</wsse:UsernameToken></wsse:Security></s:Header>"""


def _fault_detail(fault):
    # Use only protocol codes. The device's reason string may contain personal data.
    codes = {
        (v.text or "").strip().split(":")[-1] for v in fault.iter(f"{{{SOAP}}}Value")
    }
    if codes & {
        "MessageExpired",
        "InvalidTimestamp",
        "FailedCheck",
        "InvalidSecurityToken",
    }:
        return "SOAP 安全校验失败，请核对设备与电脑的时间、时区及认证方式"
    if codes & {"NotAuthorized", "FailedAuthentication", "Unauthorized"}:
        return "SOAP 授权被拒绝，请核对 ONVIF 账号、权限及设备时间"
    if codes & {"ActionNotSupported", "VersionMismatch"}:
        return "SOAP 操作不受支持，请核对 ONVIF 服务版本和端口"
    return "设备返回 SOAP 故障，请核对服务设置、时间和权限"


def _response(response, result, username, password):
    status = response.status
    if 300 <= status < 400:
        return dict(result, detail=f"已阻止 HTTP {status} 跳转，请核对台账中的目标地址")
    if status in (401, 403):
        hint = (
            "请核对 ONVIF 账号、权限及认证方式"
            if username
            else "设备要求授权，请核实 HTTPS 服务后使用登录读取"
        )
        return dict(result, detail=f"HTTP {status} · {hint}")
    if status == 404:
        return dict(result, detail="HTTP 404 · 请确认 ONVIF 已启用并核对服务端口和路径")
    if status == 429:
        return dict(result, detail="HTTP 429 · 请求过于频繁，请稍后再试")
    if status not in (200, 400, 500):
        return dict(result, detail=f"HTTP {status} · 请核对设备服务状态")
    data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        return dict(result, detail="响应超出 256 KiB，请核对服务地址")
    try:
        root = xml.fromstring(data, forbid_dtd=True)
    except (ParseError, DefusedXmlException, LookupError, ValueError):
        return dict(
            result, detail=f"HTTP {status} · 响应格式错误，请确认端口提供 ONVIF 服务"
        )
    if root.tag != f"{{{SOAP}}}Envelope" or len(root.findall(f"{{{SOAP}}}Body")) != 1:
        return dict(result, detail="未收到 SOAP 1.2 响应，请核对 ONVIF 服务端口")
    fault = root.find(f"{{{SOAP}}}Body/{{{SOAP}}}Fault")
    if fault is not None:
        return dict(result, detail=_fault_detail(fault))
    if status != 200:
        return dict(result, detail=f"HTTP {status} · 设备未能处理 ONVIF 请求")
    responses = root.findall(f"{{{SOAP}}}Body/{{{NS}}}GetDeviceInformationResponse")
    if len(responses) != 1:
        return dict(result, detail="未返回 ONVIF 设备信息，请检查服务兼容性")
    info = responses[0]
    fields = {
        "model": "Model",
        "serial": "SerialNumber",
        "firmware": "FirmwareVersion",
        "manufacturer": "Manufacturer",
    }
    values = {}
    for key, tag in fields.items():
        nodes = info.findall(f"{{{NS}}}{tag}")
        if len(nodes) > 1 or (nodes and len(nodes[0])):
            return dict(result, detail="设备信息字段重复或格式无效，请核对 ONVIF 服务")
        value = (nodes[0].text or "").strip() if nodes else ""
        if key == "manufacturer" and value:
            # Store only the local rule key, never free-form manufacturer text.
            values[key] = manufacturer(value)
            continue
        if value and len(value) <= 128 and value.isprintable():
            if username and any(
                secret and (secret == value or (len(secret) >= 4 and secret in value))
                for secret in (username.strip(), password.strip())
            ):
                return dict(result, detail="设备返回了疑似敏感内容，未保存本次设备信息")
            values[key] = value
    if not values.get("model"):
        return dict(result, detail="设备信息缺少有效型号，请核对服务兼容性")
    text = (
        "已通过单次授权请求读取 ONVIF 设备信息" if username else "已读取 ONVIF 设备信息"
    )
    return dict(result, **values, status="online", detail=text)


def read_device(row, *, username=None, password=None):
    """Issue one GetDeviceInformation to the confirmed endpoint, without redirects or retries."""
    header = ""
    if username is not None or password is not None:
        if row.get("https") is not True:
            raise ValueError("登录读取仅支持 HTTPS")
        header = _security_header(username, password)
    body = f"""<s:Envelope xmlns:s="{SOAP}" xmlns:d="{NS}">{header}
<s:Body><d:GetDeviceInformation/></s:Body></s:Envelope>""".encode("utf-8")
    result = {"id": row["id"], "status": "error"}
    conn_type = (
        http.client.HTTPSConnection if row["https"] else http.client.HTTPConnection
    )
    conn = conn_type(row["ip"], row["port"], timeout=3)
    try:
        conn.request(
            "POST",
            "/onvif/device_service",
            body,
            {
                "Content-Type": f'application/soap+xml; charset=utf-8; action="{NS}/GetDeviceInformation"',
                "Connection": "close",
            },
        )
        with conn.getresponse() as response:
            return _response(response, result, username, password)
    except ssl.SSLCertVerificationError:
        return dict(
            result, detail="HTTPS 证书验证失败，请检查证书有效期、信任链及 IP 是否匹配"
        )
    except ssl.SSLError:
        return dict(result, detail="TLS 握手失败，请确认 HTTPS 端口和协议版本")
    except TimeoutError:
        return dict(result, status="offline", detail="连接或读取超时，请检查设备和网络")
    except ConnectionRefusedError:
        return dict(
            result, status="offline", detail="设备拒绝连接，请核对服务端口及启用状态"
        )
    except (http.client.RemoteDisconnected, ConnectionError):
        return dict(result, status="offline", detail="连接中断，请核对协议和网络状态")
    except (http.client.HTTPException, ValueError):
        return dict(result, detail="服务响应格式不正确，请核对协议和端口")
    except OSError:
        return dict(
            result, status="offline", detail="无法建立连接，请核对地址及网络可达性"
        )
    finally:
        conn.close()


DISCOVERY_NS = "http://schemas.xmlsoap.org/ws/2005/04/discovery"
ADDRESS_NS = "http://schemas.xmlsoap.org/ws/2004/08/addressing"
MULTICAST = ("239.255.255.250", 3702)


def _device_address(node, ns, sender):
    # Announcements are hints. Never follow a hostname, credentials, or a different IP.
    for addr in node.findtext(f"{{{ns}}}XAddrs", "").split():
        try:
            url = urlsplit(addr)
            if (
                url.scheme not in ("http", "https")
                or url.hostname != sender
                or url.path.rstrip("/") != "/onvif/device_service"
                or url.username is not None
                or url.query
                or url.fragment
                or url.port == 0
            ):
                continue
            tls = url.scheme == "https"
            return dict(ip=sender, https=tls, port=url.port or (443 if tls else 80))
        except ValueError:
            continue
    return None


def _announcement(data, sender, token):
    try:
        root = xml.fromstring(data, forbid_dtd=True)
        if token:
            if (
                root.tag != f"{{{SOAP}}}Envelope"
                or root.findtext(
                    f"{{{SOAP}}}Header/{{{ADDRESS_NS}}}RelatesTo", ""
                ).strip()
                != token
            ):
                return None
            ns = DISCOVERY_NS
            for node in root.iterfind(
                f"{{{SOAP}}}Body/{{{ns}}}ProbeMatches/{{{ns}}}ProbeMatch"
            ):
                hint = _device_address(node, ns, sender)
                if hint:
                    return hint
        else:
            for ns in (
                DISCOVERY_NS,
                "http://docs.oasis-open.org/ws-dd/ns/discovery/2009/01",
            ):
                node = root.find(f"./{{*}}Body/{{{ns}}}Hello")
                if node is not None:
                    return _device_address(node, ns, sender)
    except (ValueError, ParseError, DefusedXmlException, LookupError):
        return None
    return None


def parse_hello(data, sender):
    """Legacy default-interface listener only accepts private senders."""
    try:
        if not ipaddress.IPv4Address(sender).is_private:
            return None
    except ValueError:
        return None
    return _announcement(data, sender, None)


def _probe(token):
    """One ONVIF video-transmitter WS-Discovery request on the selected link."""
    return f"""<s:Envelope xmlns:s="{SOAP}" xmlns:a="{ADDRESS_NS}" xmlns:d="{DISCOVERY_NS}"
 xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
<s:Header><a:MessageID>{token}</a:MessageID>
<a:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</a:To>
<a:Action>{DISCOVERY_NS}/Probe</a:Action></s:Header>
<s:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></s:Body>
</s:Envelope>""".encode("utf-8")


def _valid_host(address, network):
    return (
        address in network
        and address.packed[0] not in (0, 127)
        and not address.is_multicast
        and not address.is_reserved
        and address not in (network.network_address, network.broadcast_address)
    )


def discovery_filter(ip, prefix, ranges=None):
    """Accept only local device replies, optionally narrowed to inclusive ranges."""
    if type(prefix) is not int or not 1 <= prefix <= 30 or not isinstance(ip, str):
        raise ValueError("请选择有效的网卡和发现方式")
    adapter = ipaddress.IPv4Address(ip)
    network = ipaddress.IPv4Network((adapter, prefix), strict=False)
    if not _valid_host(adapter, network):
        raise ValueError("请重新选择有效网卡")
    spans = []
    if ranges is not None:
        if not isinstance(ranges, list) or not 1 <= len(ranges) <= 8:
            raise ValueError("请填写 1 至 8 个 IP 段")
        first, last = network.network_address, network.broadcast_address
        for item in ranges:
            if (
                not isinstance(item, dict)
                or set(item) != {"start", "end"}
                or not all(isinstance(value, str) for value in item.values())
            ):
                raise ValueError("请填写有效的起止 IP 地址")
            try:
                start = ipaddress.IPv4Address(item["start"])
                end = ipaddress.IPv4Address(item["end"])
            except ValueError:
                raise ValueError("请填写有效的起止 IPv4 地址") from None
            if any(
                addr not in (first, last) and not _valid_host(addr, network)
                for addr in (start, end)
            ):
                raise ValueError("起止 IP 必须位于所选网卡的有效网段内")
            low, high = max(start, first + 1), min(end, last - 1)
            if low > high or low == high == adapter:
                raise ValueError("请按从小到大的顺序填写包含可用设备地址的 IP 段")
            spans.append((low, high))

    def accepts(sender):
        address = ipaddress.IPv4Address(sender)
        return (
            address != adapter
            and _valid_host(address, network)
            and (not spans or any(lo <= address <= hi for lo, hi in spans))
        )

    return accepts


def discover(ip, prefix, mode, ranges=None):
    if mode not in ("probe", "hello"):
        raise ValueError("请选择有效的网卡和发现方式")
    accepts = discovery_filter(ip, prefix, ranges)
    found = {}
    token = None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            interface = socket.inet_aton(ip)
            if mode == "probe":
                sock.bind((ip, 0))
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, interface)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
                token = "urn:uuid:" + str(uuid.uuid4())
                sock.sendto(_probe(token), MULTICAST)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("", MULTICAST[1]))
                group = socket.inet_aton(MULTICAST[0]) + interface
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, group)
            deadline = time.monotonic() + (4 if token else 8)
            while len(found) < 100:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                sock.settimeout(remaining)
                try:
                    data, (sender, _) = sock.recvfrom(65535)
                except TimeoutError:
                    break
                if not accepts(sender):
                    continue
                hint = _announcement(data, sender, token)
                if hint and (sender not in found or hint["https"]):
                    found[sender] = hint
    except OSError as exc:
        raise ValueError("网卡或组播服务不可用，请刷新网卡并核对网络权限") from exc
    return sorted(found.values(), key=lambda d: ipaddress.IPv4Address(d["ip"]))


def announcements(seconds=8):
    """Listen on the default IPv4 interface without sending discovery probes."""
    found = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("", 3702))
        group = socket.inet_aton("239.255.255.250") + socket.inet_aton("0.0.0.0")
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, group)
        sock.settimeout(0.4)
        until = time.monotonic() + seconds
        while time.monotonic() < until and len(found) < 100:
            try:
                data, (sender, _) = sock.recvfrom(65535)
            except TimeoutError:
                continue
            hint = parse_hello(data, sender)
            if hint:
                found[sender] = hint
    return list(found.values())

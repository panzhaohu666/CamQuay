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
from datetime import datetime, timezone
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError
from xml.sax.saxutils import escape

from defusedxml import ElementTree as xml
from defusedxml.common import DefusedXmlException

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
    if root.tag != f"{{{SOAP}}}Envelope":
        return dict(result, detail="未收到 SOAP 1.2 响应，请核对 ONVIF 服务端口")
    fault = root.find(f"{{{SOAP}}}Body/{{{SOAP}}}Fault")
    if fault is not None:
        return dict(result, detail=_fault_detail(fault))
    if status != 200:
        return dict(result, detail=f"HTTP {status} · 设备未能处理 ONVIF 请求")
    info = root.find(f"{{{SOAP}}}Body/{{{NS}}}GetDeviceInformationResponse")
    if info is None:
        return dict(result, detail="未返回 ONVIF 设备信息，请检查服务兼容性")
    fields = {"model": "Model", "serial": "SerialNumber", "firmware": "FirmwareVersion"}
    values = {}
    for key, tag in fields.items():
        value = info.findtext(f"{{{NS}}}{tag}", "").strip()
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


def parse_hello(data, sender):
    """Treat announcements as untrusted hints and accept only the sender's own IP."""
    try:
        if not ipaddress.IPv4Address(sender).is_private:
            return None
        root = xml.fromstring(data, forbid_dtd=True)
        for ns in (
            "http://schemas.xmlsoap.org/ws/2005/04/discovery",
            "http://docs.oasis-open.org/ws-dd/ns/discovery/2009/01",
        ):
            node = root.find(f"./{{*}}Body/{{{ns}}}Hello")
            if node is None:
                continue
            for addr in node.findtext(f"{{{ns}}}XAddrs", "").split():
                url = urlsplit(addr)
                if (
                    url.scheme in ("http", "https")
                    and url.hostname == sender
                    and url.path.rstrip("/") == "/onvif/device_service"
                    and url.username is None
                ):
                    tls = url.scheme == "https"
                    return dict(
                        ip=sender, https=tls, port=url.port or (443 if tls else 80)
                    )
    except (ValueError, ParseError, DefusedXmlException, LookupError):
        return None
    return None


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

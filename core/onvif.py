"""Read-only ONVIF device information and opt-in Hello announcements."""

import http.client
import ipaddress
import socket
import ssl
import time
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as xml
from defusedxml.common import DefusedXmlException

NS = "http://www.onvif.org/ver10/device/wsdl"
SOAP = "http://www.w3.org/2003/05/soap-envelope"
BODY = f"""<s:Envelope xmlns:s="{SOAP}" xmlns:d="{NS}">
<s:Body><d:GetDeviceInformation/></s:Body></s:Envelope>""".encode()
LIMIT = 256 * 1024


def read_device(row):
    """Contact only the exact, confirmed device endpoint. No redirects or login attempts."""
    result = {"id": row["id"], "status": "error"}
    conn_type = (
        http.client.HTTPSConnection if row["https"] else http.client.HTTPConnection
    )
    conn = conn_type(row["ip"], row["port"], timeout=3)
    try:
        conn.request(
            "POST",
            "/onvif/device_service",
            BODY,
            {
                "Content-Type": f'application/soap+xml; charset=utf-8; action="{NS}/GetDeviceInformation"',
                "Connection": "close",
            },
        )
        with conn.getresponse() as response:
            if response.status in (401, 403):
                return dict(
                    result, detail=f"服务有响应，要求授权（HTTP {response.status}）"
                )
            if response.status != 200:
                return dict(result, detail=f"服务有响应，HTTP {response.status}")
            data = response.read(LIMIT + 1)
            if len(data) > LIMIT:
                return dict(result, detail="响应超出 256 KiB")
            root = xml.fromstring(data, forbid_dtd=True)
            info = root.find(f"{{{SOAP}}}Body/{{{NS}}}GetDeviceInformationResponse")
            if info is None:
                return dict(result, detail="未返回 ONVIF 设备信息")
            fields = {
                "model": "Model",
                "serial": "SerialNumber",
                "firmware": "FirmwareVersion",
            }
            for key, tag in fields.items():
                value = info.findtext(f"{{{NS}}}{tag}", "").strip()
                if value and len(value) <= 128 and value.isprintable():
                    result[key] = value
            if not result.get("model"):
                return dict(id=row["id"], status="error", detail="设备信息不完整")
            return dict(result, status="online", detail="已读取 ONVIF 设备信息")
    except ssl.SSLError:
        return dict(result, detail="TLS 连接或证书验证失败")
    except (
        http.client.HTTPException,
        ParseError,
        DefusedXmlException,
        LookupError,
        ValueError,
    ):
        return dict(result, detail="服务响应格式不正确")
    except OSError:
        return dict(
            result, status="offline", detail="连接超时、被拒绝或中断，请核对地址及端口"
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

"""Read and update an unambiguous Media1 configuration through the host's SOAP client."""

import hashlib
import re
from copy import deepcopy
from xml.etree import ElementTree as ET

from .onvif import INVALID

MEDIA = "http://www.onvif.org/ver10/media/wsdl"
M = f"{{{MEDIA}}}"
T = "{http://www.onvif.org/ver10/schema}"
BAD = "设备返回的媒体配置不完整或格式异常，无法确认可写目标"


def _response(call, operation, children):
    reply = call(operation, children)
    if not isinstance(reply, ET.Element) or reply.tag != M + operation + "Response":
        raise ValueError("未收到相应的 ONVIF Media1 操作响应")
    return reply


def _one(parent, name):
    nodes = parent.findall(T + name)
    if len(nodes) != 1 or nodes[0].get(
        "{http://www.w3.org/2001/XMLSchema-instance}nil"
    ) in ("1", "true"):
        raise ValueError(BAD)
    return nodes[0]


def _text(node):
    if len(node) or INVALID.search(node.text or ""):
        raise ValueError(BAD)
    return node.text or ""


def _token(value):
    if not value.strip() or len(value) > 64 or not value.isprintable():
        raise ValueError(BAD)
    return value


def _plain(config):
    if _text(_one(config, "Type")) != "Text":
        return None
    text = _one(config, "TextString")
    if _text(_one(text, "Type")) != "Plain":
        return None
    _token(_text(_one(config, "VideoSourceConfigurationToken")))
    return _one(text, "PlainText")


def _rate(config):
    return _one(_one(config, "RateControl"), "BitrateLimit")


def _positive(value):
    if not re.fullmatch(r"[0-9]{1,10}", value) or int(value) < 1:
        raise ValueError("码率必须为正整数")
    return str(int(value))


def inspect_media(call, kind):
    """Return the display value and a private copy of the selected configuration."""
    if kind == "osd":
        reply = _response(call, "GetOSDs", [])
        seen = set()
        candidates = []
        for config in reply:
            token = _token(config.get("token", ""))
            if config.tag != M + "OSDs" or token in seen:
                raise ValueError(BAD)
            seen.add(token)
            plain = _plain(config)
            if plain is not None:
                candidates.append((_text(plain), config))
        if len(candidates) != 1:
            raise ValueError("需要且仅支持一个已有的 Plain 纯文本 OSD")
        display, selected = candidates[0]
    elif kind == "bitrate":
        reply = _response(call, "GetVideoEncoderConfigurations", [])
        if len(reply) != 1 or reply[0].tag != M + "Configurations":
            raise ValueError("需要且仅支持一个视频编码配置，无法自动选择主辅码流")
        selected = reply[0]
        _token(selected.get("token", ""))
        display = _positive(_text(_rate(selected)).strip())
    else:
        raise ValueError("不支持此媒体配置项")
    snapshot = deepcopy(selected)
    snapshot.tail = None
    return display, snapshot


def fingerprint(state):
    """Include the device token and vendor extensions but ignore XML indentation."""
    node = deepcopy(state)
    for item in node.iter():
        if len(item) and not (item.text or "").strip():
            item.text = None
        if not (item.tail or "").strip():
            item.tail = None
    normalized = ET.canonicalize(ET.tostring(node, encoding="unicode"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def write_media(call, kind, state, value):
    """Write one field and return the expected fingerprint in the read format."""
    if (
        not isinstance(state, ET.Element)
        or not isinstance(value, str)
        or INVALID.search(value)
    ):
        raise ValueError("媒体设置值或预检数据无效")
    config = deepcopy(state)
    _token(config.get("token", ""))
    if kind == "osd" and config.tag == M + "OSDs":
        plain = _plain(config)
        if plain is None:
            raise ValueError(BAD)
        plain.text = value
        config.tag = M + "OSD"
        reply = _response(call, "SetOSD", [config])
    elif kind == "bitrate" and config.tag == M + "Configurations":
        _rate(config).text = _positive(value)
        config.tag = M + "Configuration"
        persist = ET.Element(M + "ForcePersistence")
        persist.text = "true"
        reply = _response(call, "SetVideoEncoderConfiguration", [config, persist])
    else:
        raise ValueError("预检配置类型不匹配，请重新预检")
    if len(reply) or (reply.text or "").strip():
        raise ValueError("设备未返回有效的写入确认，请回读核对实际配置")
    expected = deepcopy(config)
    expected.tag = state.tag
    return fingerprint(expected)

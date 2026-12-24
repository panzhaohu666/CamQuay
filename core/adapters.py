"""Local ONVIF identity hints. No vendor-specific operations or network requests."""

import re

SOURCES = {
    "reported": "设备自报",
    "model": "型号推断",
    "conflict": "信息冲突",
    "unknown": "未识别",
    "disabled": "规则停用",
    "demo": "演示数据",
}

_PROFILES = {
    "hikvision": ("海康威视", "核对集成协议中的 ONVIF 开关和独立用户权限。"),
    "dahua": ("大华", "核对 ONVIF 服务、账号权限和设备时区。"),
    "uniview": ("宇视", "核对 ONVIF 接入设置、认证方式和服务端口。"),
    "generic": ("通用 ONVIF", "按设备说明书核对 ONVIF 服务和认证方式。"),
}

_ALIASES = {
    "hikvision": {
        "hikvision",
        "海康威视",
        "杭州海康威视数字技术股份有限公司",
        "hangzhou hikvision digital technology",
        "hikvision digital technology",
    },
    "dahua": {
        "dahua",
        "大华",
        "大华股份",
        "大华技术",
        "浙江大华技术股份有限公司",
        "zhejiang dahua technology",
        "dahua technology",
    },
    "uniview": {
        "unv",
        "uniview",
        "宇视",
        "宇视科技",
        "浙江宇视科技有限公司",
        "zhejiang uniview technologies",
        "uniview technologies",
    },
}

# IPC and NVR without a brand prefix are shared by multiple manufacturers.
_MODELS = {
    "hikvision": r"I?DS-(?:2CD[0-9][A-Z0-9][0-9]{2}|2DE[0-9]{2}|(?:76|77|86|96)[0-9]{2}NI)",
    "dahua": r"DHI?-(?:IPC-[A-Z]{1,5}[0-9]{3}|(?:NVR|XVR)[0-9]{3})",
    "uniview": r"(?:UNV|UNIVIEW)-(?:IPC|NVR)[0-9]{3}",
}


def manufacturer(text: str) -> str:
    """Keep absent evidence distinct from an explicitly unrecognised manufacturer."""
    if not text or not text.strip():
        return ""
    if len(text) > 128 or not text.isprintable():
        return "generic"
    name = " ".join(text.lower().split())
    name = re.sub(r" co\.?\s*[,，]?\s*ltd\.?$", "", name)
    for key, names in _ALIASES.items():
        if name in names:
            return key
    return "generic"


def model_vendor(text: str) -> str:
    if not text or len(text) > 128 or not text.isprintable():
        return ""
    model = text.strip()
    if not re.fullmatch(r"[A-Za-z0-9./()_-]+", model):
        return ""
    for key, pattern in _MODELS.items():
        if re.match(pattern, model.upper()):
            return key
    return ""


def profiles(disabled: set[str]) -> list[dict]:
    return [
        dict(
            key=key,
            name=name,
            enabled=key == "generic" or key not in disabled,
            description=description,
        )
        for key, (name, description) in _PROFILES.items()
    ]


def _advice(row, key):
    status = row.get("status")
    detail = row.get("detail", "")
    if status == "offline":
        return "先核对供电、网络和设备地址。"
    if status == "error" and ("证书" in detail or "TLS" in detail):
        return "核对 HTTPS 端口、证书信任链和证书中的设备 IP。"
    if not row.get("https"):
        return "登录读取前请核对 HTTPS 端口和证书。"
    if status == "error" and any(
        tag in detail for tag in ("401", "403", "授权", "认证")
    ):
        return "核对 ONVIF 账号权限、认证方式和设备时间。"
    return _PROFILES[key][1]


def identify(row: dict, reported: str, disabled: set[str], demo: bool = False) -> dict:
    """Use only normalised evidence. Never echo raw device fields in a hint."""
    inferred = model_vendor(row.get("model", ""))
    match = reported or inferred
    key = "generic"
    brand = _PROFILES[key][0]
    if reported and inferred and reported != inferred:
        source = "conflict"
        advice = "厂商与型号信息冲突，请核对设备铭牌和台账。"
    elif match not in _ALIASES:
        source = "unknown"
        advice = _advice(row, key)
    elif match in disabled:
        source = "disabled"
        brand = _PROFILES[match][0]
        advice = "该品牌规则已停用，使用通用 ONVIF。"
    else:
        key = match
        brand = _PROFILES[key][0]
        source = "demo" if demo and reported else "reported" if reported else "model"
        advice = _PROFILES[key][1] if source == "demo" else _advice(row, key)
    return dict(id=row["id"], key=key, brand=brand, source=source, advice=advice)

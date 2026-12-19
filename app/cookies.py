from __future__ import annotations

import re
from typing import Any

MAX_COOKIE_LENGTH = 16384

_NAME_RE = re.compile(r"^[A-Za-z0-9_\-\.\[\]]+$")
_TOKEN_RE = re.compile(r'"([^"]*)"|\'([^\']*)\'|(\S+)')
_CURL_HEADER_RE = re.compile(r"(?:^|[\\'\"\s])cookie\s*:\s*([^'\"\\\r\n]+)", re.IGNORECASE)


class CookieParseError(ValueError):
    """Cookie 文本无法解析为有效的 Cookie 请求头。"""


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for match in _TOKEN_RE.finditer(text):
        for group in match.groups():
            if group is not None:
                tokens.append(group)
                break
    return tokens


def _clean_curl_value(value: str) -> str:
    text = (value or "").strip()
    while text.endswith("^") or text.endswith("\\"):
        text = text[:-1].rstrip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1].strip()
    return text.strip()


def _extract_from_curl(text: str) -> str | None:
    patterns = (
        r"(?:^|\s)(?:-H|--header)\s+\^?\"cookie\s*:\s*(.+?)\^?\"",
        r"(?:^|\s)(?:-H|--header)\s+'cookie\s*:\s*(.+?)'",
        r"(?:^|\s)(?:-H|--header)\s+cookie\s*:\s*([^\s'\"\\]+)",
        r"(?:^|\s)(?:-b|--cookie)\s+\^?\"([^\"]+)\^?\"",
        r"(?:^|\s)(?:-b|--cookie)\s+'([^']+)'",
        r"(?:^|\s)(?:-b|--cookie)\s+([^\s'\"\\]+)",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)
        if match:
            value = _clean_curl_value(match.group(1))
            if value and "=" in value:
                return value
    attached = re.search(r"(?:^|\s)--cookie=(?:'([^']*)'|\"([^\"]*)\"|([^\s]+))", text, flags=re.IGNORECASE)
    if attached:
        value = _clean_curl_value(next((g for g in attached.groups() if g is not None), ""))
        if value and "=" in value:
            return value
    tokens = _tokenize(text)
    for i, token in enumerate(tokens):
        low = token.lower().strip()
        nxt = tokens[i + 1].strip() if i + 1 < len(tokens) else ""
        if low in ("-h", "--header") and nxt.lower().startswith("cookie:"):
            return _clean_curl_value(nxt[7:])
        if low in ("-b", "--cookie") and "=" in nxt:
            return _clean_curl_value(nxt)
        if low.startswith("cookie:"):
            return _clean_curl_value(token[7:])
    match = _CURL_HEADER_RE.search(text)
    if match:
        return _clean_curl_value(match.group(1))
    return None


def _normalize_cookie_header(value: str) -> str:
    text = (value or "").strip()
    if text.lower().startswith("cookie:"):
        text = text[7:].strip()
    text = text.replace("\r", " ").replace("\n", " ")
    ordered: dict[str, str] = {}
    for piece in text.split(";"):
        piece = piece.strip()
        if not piece or "=" not in piece:
            continue
        name, val = piece.split("=", 1)
        name = name.strip()
        val = val.strip()
        if not name or not _NAME_RE.match(name):
            continue
        ordered[name] = val
    return "; ".join(f"{name}={val}" for name, val in ordered.items())


def looks_like_curl(text: str) -> bool:
    raw = (text or "").strip()
    if not raw:
        return False
    low = raw.lower()
    if re.search(r"(^|[\\/\s])curl(\.exe)?(\s|$)", low):
        return True
    if "--header" in low or "--cookie" in low:
        return True
    if re.search(r"(^|\s)-h\s+['\"]?cookie\s*:", raw, flags=re.IGNORECASE):
        return True
    return False


def normalize_cookie_input(text: str) -> dict[str, Any]:
    """把用户粘贴的 Cookie 请求头或 DevTools「Copy as cURL」命令规范化为 Cookie 字符串。"""
    raw = (text or "").strip()
    if not raw:
        raise CookieParseError("请粘贴 Cookie 或 DevTools 复制的 cURL 命令")
    if len(raw) > 40000:
        raise CookieParseError("输入内容过长：请只粘贴 Cookie 或单条请求的 cURL 命令")

    detected_source = "header"
    header = raw
    if looks_like_curl(raw):
        detected_source = "curl"
        extracted = _extract_from_curl(raw)
        if not extracted:
            raise CookieParseError(
                "未能从 cURL 命令中提取 Cookie：需要包含 -H 'cookie: ...' 或 -b '...'，请复制 h5api.m.goofish.com 搜索请求的 cURL"
            )
        header = extracted

    normalized = _normalize_cookie_header(header)
    if not normalized:
        raise CookieParseError("Cookie 格式不正确：应形如 name=value; name2=value2 ...")
    if len(normalized) > MAX_COOKIE_LENGTH:
        raise CookieParseError(f"Cookie 长度超出限制（最多 {MAX_COOKIE_LENGTH} 字符）")
    names = [piece.split("=", 1)[0].strip() for piece in normalized.split(";")]
    return {
        "cookie": normalized,
        "names": names,
        "count": len(names),
        "length": len(normalized),
        "source": detected_source,
    }


def is_loopback_host(host: str | None) -> bool:
    return (host or "").strip().lower() in {"127.0.0.1", "::1", "localhost", "testclient", "::ffff:127.0.0.1"}

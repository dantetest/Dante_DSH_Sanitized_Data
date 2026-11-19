# -*- coding: utf-8 -*-
"""Analytics 纯逻辑：服务映射、来源 IP 提取、Nginx syslog 解析。

这个模块不依赖 FastAPI/Postgres，方便在本地/容器里单独跑单元测试。
"""
from __future__ import annotations

import ipaddress
import re
from datetime import datetime, timezone
from typing import Any, Mapping
from urllib.parse import urlsplit

SERVICES = ("sd", "buysd")

# 生产域名 -> 服务名；其它域名可显式传 service。
HOST_SERVICES = {
    "sd.blctek.com": "sd",
    "www.sd.blctek.com": "sd",
    "buysd.blctek.com": "buysd",
    "www.buysd.blctek.com": "buysd",
}

_ISO_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2}T[^|]+)\|([^|]*)\|([^|]*)\|([^|]*)\|([^|]*)\|(.*)$"
)


def _header(headers: Mapping[str, str] | None, name: str) -> str:
    if not headers:
        return ""
    try:
        value = headers.get(name)
    except Exception:
        value = None
    if value is None:
        lower = name.lower()
        for key, val in headers.items():
            if str(key).lower() == lower:
                return str(val or "")
        return ""
    return str(value or "")


def normalize_host(host: str | None) -> str:
    text = str(host or "").strip().lower()
    if text.startswith("["):
        end = text.find("]")
        if end != -1:
            return text[1:end]
    if text.count(":") == 1 and "." in text:
        text = text.rsplit(":", 1)[0]
    return text.rstrip(".")


def normalize_service(service: str | None = None, host: str | None = None) -> str | None:
    """把 sd / buysd / sd.blctek.com 归一到固定服务名。"""
    raw = str(service or "").strip().lower()
    if raw in SERVICES:
        return raw
    hostname = normalize_host(host)
    if hostname in HOST_SERVICES:
        return HOST_SERVICES[hostname]
    if hostname.startswith("buysd."):
        return "buysd"
    if hostname == "sd" or hostname.startswith("sd."):
        return "sd"
    return None


def normalize_ip(value: Any) -> str | None:
    """去掉端口/方括号，返回规范 IP；非法值返回 None。"""
    raw = str(value or "").strip().strip('"').strip("'")
    if not raw or raw.lower() in {"-", "unknown", "none", "null", "n/a"}:
        return None
    # IPv6: [::1]:1234
    if raw.startswith("["):
        end = raw.find("]")
        if end == -1:
            return None
        host = raw[1:end]
        rest = raw[end + 1:]
        if rest and not rest.startswith(":"):
            return None
        raw = host
    elif raw.count(":") == 1 and "." in raw:
        host, port = raw.rsplit(":", 1)
        if port.isdigit():
            raw = host
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return None
    return ip.compressed


def _usable_client_ip(value: Any) -> str | None:
    ip_text = normalize_ip(value)
    if not ip_text:
        return None
    ip = ipaddress.ip_address(ip_text)
    if ip.is_loopback or ip.is_unspecified:
        return None
    return ip_text


def extract_source_ip(
    headers: Mapping[str, str] | None,
    remote_addr: str | None = None,
) -> str | None:
    """优先 X-Real-IP，其次 X-Forwarded-For 第一跳；排除 127.0.0.1/::1。

    真实链路：客户端 -> 外层代理 -> Nginx -> 源站。
    Nginx 的 $remote_addr 可能是 127.0.0.1，因此必须从转发头里找回客户端 IP。
    若所有候选都是回环地址或非法值，返回 None（统计中显示为“未知”）。
    """
    x_real = _header(headers, "X-Real-IP")
    x_forwarded = _header(headers, "X-Forwarded-For")

    candidates: list[Any] = []
    if x_real.strip():
        candidates.append(x_real)
    # XFF 标准格式：client, proxy1, proxy2；从前往后找第一个非回环地址。
    for part in x_forwarded.split(","):
        if part.strip():
            candidates.append(part.strip())
    # 最后才把直连地址作为兜底，避免把 127.0.0.1 误记为客户。
    if remote_addr:
        candidates.append(remote_addr)

    for candidate in candidates:
        ip = _usable_client_ip(candidate)
        if ip:
            return ip
    return None


def normalize_path(path: Any) -> str:
    """只保留 path，去掉 query/fragment；限制长度，避免异常长路径入库。"""
    raw = str(path or "").strip()
    if not raw:
        return "/"
    if raw == "*":
        return "*"
    parsed = urlsplit(raw)
    value = parsed.path if parsed.scheme or parsed.netloc or parsed.query else raw.split("?", 1)[0]
    if not value:
        value = "/"
    if not value.startswith("/"):
        value = "/" + value
    return value[:2048]


def parse_access_time(value: Any, fallback: datetime | None = None) -> datetime:
    text = str(value or "").strip()
    if text:
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            pass
    return fallback or datetime.now(timezone.utc)


def make_event(
    *,
    service: str | None = None,
    host: str | None = None,
    path: Any = None,
    headers: Mapping[str, str] | None = None,
    remote_addr: str | None = None,
    occurred_at: Any = None,
) -> dict[str, Any] | None:
    svc = normalize_service(service, host)
    if not svc:
        return None
    clean_path = normalize_path(path)
    if not clean_path:
        return None
    return {
        "occurred_at": parse_access_time(occurred_at),
        "service": svc,
        "path": clean_path,
        "source_ip": extract_source_ip(headers, remote_addr),
    }


def parse_syslog_line(line: str) -> dict[str, Any] | None:
    """解析 Nginx access_log 的 syslog 消息。

    log_format 约定（6 段，用 | 分隔）：
      $time_iso8601|$host|$uri|$remote_addr|$http_x_real_ip|$http_x_forwarded_for

    Nginx 会加 syslog 前缀（<190>Nov ... tag:），这里用正则找到时间戳后的 6 段。
    """
    text = str(line or "").strip()
    if not text:
        return None
    match = _ISO_RE.search(text)
    if not match:
        return None
    when, host, path, remote, x_real, x_forwarded = match.groups()
    headers = {"X-Real-IP": x_real, "X-Forwarded-For": x_forwarded}
    return make_event(
        host=host,
        path=path,
        headers=headers,
        remote_addr=remote,
        occurred_at=when,
    )


def service_label(service: str) -> str:
    return {"sd": "sd", "buysd": "buysd"}.get(service, service)

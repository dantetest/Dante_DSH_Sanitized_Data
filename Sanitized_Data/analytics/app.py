# -*- coding: utf-8 -*-
"""sd / buysd 访问统计服务。

架构：
  Nginx access_log --syslog UDP--> 本服务 --批量写入--> PostgreSQL 18
  Nginx mirror / 自定义采集 --HTTP /collect--> 本服务

只记录：时间、服务、路径、来源 IP。
不记录 query、Cookie、请求体或用户内容。
"""
from __future__ import annotations

import base64
import json
import logging
import os
import queue
import secrets
import socketserver
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

try:
    from .logic import make_event, normalize_service, parse_syslog_line
except ImportError:  # uvicorn app:app（非包方式）
    from logic import make_event, normalize_service, parse_syslog_line

BASE_DIR = Path(__file__).resolve().parent
SCHEMA_SQL = (BASE_DIR / "schema.sql").read_text(encoding="utf-8")
TEMPLATES = Jinja2Templates(directory=str(BASE_DIR / "templates"))

LOG = logging.getLogger("analytics")
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(message)s",
)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://analytics:analytics@127.0.0.1:5433/sd_analytics",
)
SYSLOG_PORT = int(os.getenv("SYSLOG_PORT", "5514") or "0")
DISPLAY_TZ = ZoneInfo(os.getenv("DISPLAY_TZ", "Asia/Shanghai"))
AUTH_USER = os.getenv("ANALYTICS_USER", "")
AUTH_PASSWORD = os.getenv("ANALYTICS_PASSWORD", "")
DASHBOARD_DEFAULT_DAYS = int(os.getenv("DASHBOARD_DEFAULT_DAYS", "7"))


# ── 认证 ────────────────────────────────────────────────────────────────
def require_auth(request: Request) -> None:
    """可选 HTTP Basic；不配置 ANALYTICS_USER 时不启用（默认只绑 127.0.0.1）。"""
    if not AUTH_USER:
        return
    raw = request.headers.get("authorization", "")
    if not raw.startswith("Basic "):
        raise HTTPException(
            status_code=401,
            detail="需要登录",
            headers={"WWW-Authenticate": 'Basic realm="sd-analytics"'},
        )
    try:
        decoded = base64.b64decode(raw[6:]).decode("utf-8")
        user, password = decoded.split(":", 1)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="认证失败") from exc
    if not (secrets.compare_digest(user, AUTH_USER)
            and secrets.compare_digest(password, AUTH_PASSWORD)):
        raise HTTPException(
            status_code=401,
            detail="认证失败",
            headers={"WWW-Authenticate": 'Basic realm="sd-analytics"'},
        )


# ── 数据库 ──────────────────────────────────────────────────────────────
def ensure_schema(pool: ConnectionPool) -> None:
    with pool.connection() as conn:
        for statement in SCHEMA_SQL.split(";"):
            statement = statement.strip()
            if statement:
                conn.execute(statement)


def open_pool_with_retry(attempts: int = 45, delay: float = 2.0) -> ConnectionPool:
    last: Exception | None = None
    for index in range(1, attempts + 1):
        pool = ConnectionPool(
            conninfo=DATABASE_URL,
            min_size=1,
            max_size=4,
            timeout=20,
            open=False,
        )
        try:
            pool.open(wait=True, timeout=20)
            ensure_schema(pool)
            LOG.info("数据库连接成功（第 %s 次）", index)
            return pool
        except Exception as exc:
            last = exc
            try:
                pool.close()
            except Exception:
                pass
            LOG.warning("数据库未就绪（%s/%s）：%s", index, attempts, exc)
            time.sleep(delay)
    raise RuntimeError(f"数据库连接失败：{last}")


class EventWriter:
    """异步批量写库；采集端不能被数据库慢查询阻塞。"""

    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool
        self.queue: queue.Queue[dict[str, Any]] = queue.Queue(
            maxsize=int(os.getenv("INGEST_QUEUE_SIZE", "20000"))
        )
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="analytics-writer", daemon=True)
        self.dropped = 0

    def start(self) -> None:
        self.thread.start()

    def put(self, event: dict[str, Any]) -> None:
        try:
            self.queue.put_nowait(event)
        except queue.Full:
            self.dropped += 1
            if self.dropped % 100 == 1:
                LOG.warning("采集队列已满，累计丢弃 %s 条", self.dropped)

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=10)

    def _run(self) -> None:
        while not self.stop_event.is_set() or not self.queue.empty():
            batch: list[dict[str, Any]] = []
            try:
                first = self.queue.get(timeout=0.5)
                batch.append(first)
                while len(batch) < 500:
                    try:
                        batch.append(self.queue.get_nowait())
                    except queue.Empty:
                        break
            except queue.Empty:
                continue
            try:
                self._insert(batch)
            except Exception as exc:
                LOG.error("写入访问记录失败（%s 条）：%s", len(batch), exc)

    def _insert(self, batch: list[dict[str, Any]]) -> None:
        rows = [
            (item["occurred_at"], item["service"], item["path"], item["source_ip"])
            for item in batch
            if item.get("service") and item.get("path")
        ]
        if not rows:
            return
        with self.pool.connection() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO access_events (occurred_at, service, path, source_ip)"
                    " VALUES (%s, %s, %s, %s)",
                    rows,
                )


# ── syslog 采集 ─────────────────────────────────────────────────────────
class _SyslogHandler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        data = self.request[0]
        text = data.decode("utf-8", errors="replace")
        writer: EventWriter = self.server.writer  # type: ignore[attr-defined]
        for line in text.splitlines():
            event = parse_syslog_line(line)
            if event:
                writer.put(event)
            elif line.strip():
                LOG.warning("无法解析 syslog 行：%s", line[:300])


class _SyslogServer(socketserver.ThreadingUDPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, addr: tuple[str, int], writer: EventWriter) -> None:
        self.writer = writer
        super().__init__(addr, _SyslogHandler)


def start_syslog(writer: EventWriter) -> _SyslogServer | None:
    if not SYSLOG_PORT:
        return None
    try:
        server = _SyslogServer(("0.0.0.0", SYSLOG_PORT), writer)
    except OSError as exc:
        LOG.error("syslog 监听失败 0.0.0.0:%s：%s", SYSLOG_PORT, exc)
        return None
    thread = threading.Thread(target=server.serve_forever, name="analytics-syslog", daemon=True)
    thread.start()
    LOG.info("syslog 监听 0.0.0.0:%s/udp", SYSLOG_PORT)
    return server


# ── 查询 ────────────────────────────────────────────────────────────────
def _parse_datetime(value: str | None, *, end: bool = False) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    if len(text) == 10:  # date
        try:
            day = datetime.strptime(text, "%Y-%m-%d").date()
        except ValueError:
            return None
        local = datetime.combine(day, datetime.min.time(), tzinfo=DISPLAY_TZ)
        if end:
            local = local + timedelta(days=1) - timedelta(microseconds=1)
        return local.astimezone(timezone.utc)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=DISPLAY_TZ)
    return parsed.astimezone(timezone.utc)


def resolve_range(start: str | None, end: str | None) -> tuple[datetime, datetime]:
    end_dt = _parse_datetime(end, end=True) or datetime.now(timezone.utc)
    start_dt = _parse_datetime(start) or (end_dt - timedelta(days=DASHBOARD_DEFAULT_DAYS))
    if start_dt >= end_dt:
        raise HTTPException(status_code=400, detail="开始时间必须早于结束时间")
    return start_dt, end_dt


def _valid_group(group: str) -> str:
    return group if group in {"path", "ip"} else "path"


def query_stats(
    pool: ConnectionPool,
    *,
    service: str | None,
    start_dt: datetime,
    end_dt: datetime,
    group: str,
    limit: int,
) -> dict[str, Any]:
    group = _valid_group(group)
    where = ["occurred_at >= %s", "occurred_at < %s"]
    params: list[Any] = [start_dt, end_dt]
    if service:
        where.append("service = %s")
        params.append(service)
    where_sql = " AND ".join(where)

    with pool.connection() as conn:
        conn.row_factory = dict_row
        total = conn.execute(
            f"SELECT count(*)::bigint AS visits,"
            f" count(DISTINCT source_ip)::bigint AS unique_ips,"
            f" count(DISTINCT path)::bigint AS unique_paths"
            f" FROM access_events WHERE {where_sql}",
            params,
        ).fetchone() or {}

        by_service = conn.execute(
            f"SELECT service, count(*)::bigint AS visits"
            f" FROM access_events WHERE {where_sql}"
            f" GROUP BY service ORDER BY service",
            params,
        ).fetchall()

        if group == "ip":
            label_sql = "COALESCE(host(source_ip), '(未知)') AS label"
            group_sql = "source_ip"
        else:
            label_sql = "path AS label"
            group_sql = "path"
        rows = conn.execute(
            f"SELECT {label_sql},"
            f" count(*)::bigint AS visits,"
            f" count(DISTINCT source_ip)::bigint AS unique_ips,"
            f" count(DISTINCT path)::bigint AS unique_paths"
            f" FROM access_events WHERE {where_sql}"
            f" GROUP BY {group_sql}"
            f" ORDER BY visits DESC, label ASC LIMIT %s",
            params + [limit],
        ).fetchall()

        daily = conn.execute(
            f"SELECT to_char(occurred_at AT TIME ZONE INTERVAL '+08:00', 'YYYY-MM-DD') AS day,"
            f" count(*)::bigint AS visits"
            f" FROM access_events WHERE {where_sql}"
            f" GROUP BY 1 ORDER BY 1",
            params,
        ).fetchall()

    rows = [dict(row) for row in rows]
    max_visits = max([int(row.get("visits") or 0) for row in rows], default=1)
    return {
        "total": dict(total),
        "by_service": [dict(row) for row in by_service],
        "rows": rows,
        "daily": [dict(row) for row in daily],
        "max_visits": max_visits,
        "group": group,
        "service": service or "all",
        "start": start_dt.astimezone(DISPLAY_TZ).isoformat(),
        "end": end_dt.astimezone(DISPLAY_TZ).isoformat(),
    }


def _fmt_input(value: datetime) -> str:
    return value.astimezone(DISPLAY_TZ).strftime("%Y-%m-%dT%H:%M")


# ── 应用 ────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = open_pool_with_retry()
    writer = EventWriter(pool)
    writer.start()
    syslog = start_syslog(writer)
    app.state.pool = pool
    app.state.writer = writer
    app.state.syslog = syslog
    try:
        yield
    finally:
        if syslog is not None:
            syslog.shutdown()
            syslog.server_close()
        writer.stop()
        pool.close()
        LOG.info("服务已停止")


app = FastAPI(title="sd / buysd access analytics", version="1.0.0", lifespan=lifespan)


@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    return {"ok": True, "service": "sd-analytics"}


@app.get("/collect")
@app.post("/collect")
async def collect(request: Request, service: str | None = None,
                  path: str | None = None) -> JSONResponse:
    """HTTP 采集入口，供 Nginx mirror/自定义采集使用。

    可传 query：?service=sd&path=/foo
    或 JSON：{"service":"sd","path":"/foo","time":"2026-..."}
    IP 从 X-Real-IP / X-Forwarded-For 读取，127.0.0.1 会被排除。
    """
    body: dict[str, Any] = {}
    raw = await request.body()
    if raw:
        try:
            parsed = json.loads(raw.decode("utf-8"))
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            body = {}

    service_value = (
        body.get("service")
        or service
        or request.headers.get("x-analytics-service")
        or request.query_params.get("service")
    )
    path_value = (
        body.get("path")
        or path
        or request.headers.get("x-original-uri")
        or request.headers.get("x-analytics-path")
        or request.query_params.get("path")
    )
    host_value = body.get("host") or request.headers.get("host")
    event = make_event(
        service=service_value,
        host=host_value,
        path=path_value,
        headers=request.headers,
        remote_addr=request.client.host if request.client else None,
        occurred_at=body.get("time") or request.headers.get("x-analytics-time"),
    )
    if not event:
        raise HTTPException(status_code=400, detail="service/path 无效")
    writer: EventWriter = request.app.state.writer
    writer.put(event)
    return JSONResponse({"ok": True})


@app.get("/api/stats")
async def api_stats(
    request: Request,
    service: str = "all",
    start: str = "",
    end: str = "",
    group: str = "path",
    limit: int = 50,
) -> dict[str, Any]:
    require_auth(request)
    svc = None if service in {"", "all"} else normalize_service(service)
    if service not in {"", "all"} and not svc:
        raise HTTPException(status_code=400, detail="service 只能是 sd/buysd/all")
    start_dt, end_dt = resolve_range(start or None, end or None)
    limit = max(1, min(int(limit), 200))
    pool: ConnectionPool = request.app.state.pool
    return query_stats(
        pool, service=svc, start_dt=start_dt, end_dt=end_dt,
        group=group, limit=limit,
    )


@app.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    service: str = "all",
    start: str = "",
    end: str = "",
    group: str = "path",
    limit: int = 50,
):
    require_auth(request)
    svc = None if service in {"", "all"} else normalize_service(service)
    if service not in {"", "all"} and not svc:
        raise HTTPException(status_code=400, detail="service 只能是 sd/buysd/all")
    start_dt, end_dt = resolve_range(start or None, end or None)
    limit = max(1, min(int(limit), 200))
    pool: ConnectionPool = request.app.state.pool
    data = query_stats(
        pool, service=svc, start_dt=start_dt, end_dt=end_dt,
        group=group, limit=limit,
    )
    return TEMPLATES.TemplateResponse(
        request,
        "dashboard.html",
        {
            "data": data,
            "service": service if service in {"sd", "buysd"} else "all",
            "group": _valid_group(group),
            "start_input": _fmt_input(start_dt),
            "end_input": _fmt_input(end_dt),
            "limit": limit,
        },
    )

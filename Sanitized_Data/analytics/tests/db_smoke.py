# -*- coding: utf-8 -*-
"""用 pgserver（本地临时 PostgreSQL）验证 schema 和聚合 SQL；不属于生产依赖。"""
from __future__ import annotations

import shutil
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import pgserver  # type: ignore
import psycopg
from psycopg_pool import ConnectionPool

from app import EventWriter, query_stats, SCHEMA_SQL


def main() -> int:
    (BASE / ".tmp").mkdir(exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="analytics-pg-", dir=str(BASE / ".tmp")))
    server = None
    pool = None
    try:
        server = pgserver.get_server(tmp / "pgdata", cleanup_mode="delete")
        uri = server.get_uri()
        print("db", uri.split("@")[-1])
        with psycopg.connect(uri) as conn:
            for statement in SCHEMA_SQL.split(";"):
                if statement.strip():
                    conn.execute(statement)
        pool = ConnectionPool(conninfo=uri, min_size=1, max_size=2, open=True)
        now = datetime.now(timezone.utc)
        rows = [
            (now - timedelta(minutes=3), "sd", "/", "203.0.113.10"),
            (now - timedelta(minutes=2), "sd", "/", "203.0.113.11"),
            (now - timedelta(minutes=1), "sd", "/login", "203.0.113.10"),
            (now, "buysd", "/order.html", None),
        ]
        with psycopg.connect(uri) as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO access_events (occurred_at, service, path, source_ip)"
                    " VALUES (%s,%s,%s,%s)", rows,
                )
            conn.commit()
        # 直接调用 EventWriter 的批量写入，验证 executemany 路径
        EventWriter(pool)._insert([
            {"occurred_at": now, "service": "sd", "path": "/writer", "source_ip": "203.0.113.12"},
        ])
        data = query_stats(
            pool, service=None, start_dt=now - timedelta(days=1),
            end_dt=now + timedelta(days=1), group="path", limit=20,
        )
        print("total", data["total"])
        print("rows", data["rows"])
        print("ip rows", query_stats(
            pool, service="buysd", start_dt=now - timedelta(days=1),
            end_dt=now + timedelta(days=1), group="ip", limit=20,
        )["rows"])
        assert data["total"]["visits"] == 5, data
        assert data["total"]["unique_ips"] == 3, data
        print("DB SMOKE OK")
        return 0
    finally:
        if pool is not None:
            pool.close()
        if server is not None:
            try:
                server.cleanup()
            except Exception as exc:
                print("cleanup warning:", exc)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

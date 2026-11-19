# -*- coding: utf-8 -*-
"""手动端到端验证：pgserver + FastAPI + 采集/查询/面板。

运行：python -X utf8 analytics/tests/integration_http.py
需要本地安装 pgserver（仅测试依赖，生产用 Docker PostgreSQL 18）。
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import pgserver  # type: ignore
from fastapi.testclient import TestClient

tmp = Path(tempfile.mkdtemp(prefix="analytics-http-", dir=str(BASE / ".tmp")))
server = None
try:
    server = pgserver.get_server(tmp / "pgdata", cleanup_mode="delete")
    os.environ["DATABASE_URL"] = server.get_uri()
    os.environ["SYSLOG_PORT"] = "0"
    import app as analytics_app

    with TestClient(analytics_app.app) as client:
        r = client.post(
            "/collect",
            json={"service": "sd", "path": "/login?token=secret"},
            headers={"X-Real-IP": "203.0.113.50"},
        )
        print("collect", r.status_code, r.json())
        r = client.get("/api/stats?service=sd&group=path")
        print("stats", r.status_code, r.json()["total"], r.json()["rows"])
        r = client.get("/")
        print("dashboard", r.status_code, "sd / buysd" in r.text)
        assert r.status_code == 200
        assert "sd / buysd 访问统计" in r.text
    print("HTTP SMOKE OK")
finally:
    if server is not None:
        try:
            server.cleanup()
        except Exception as exc:
            print("cleanup warning:", exc)
    shutil.rmtree(tmp, ignore_errors=True)

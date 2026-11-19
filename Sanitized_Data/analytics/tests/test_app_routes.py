# -*- coding: utf-8 -*-
"""FastAPI 路由测试：不启动真实 Postgres，用 mock 隔离 lifespan。"""
from __future__ import annotations

import sys
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import app as analytics_app  # noqa: E402


class FakePool:
    @contextmanager
    def connection(self):
        yield object()

    def close(self):
        pass


class TestRoutes(unittest.TestCase):
    def test_health_and_collect(self):
        fake_pool = FakePool()
        with patch.object(analytics_app, "open_pool_with_retry", return_value=fake_pool), \
             patch.object(analytics_app, "start_syslog", return_value=None), \
             patch.object(analytics_app.EventWriter, "start", lambda self: None), \
             patch.object(analytics_app.EventWriter, "stop", lambda self: None):
            with TestClient(analytics_app.app) as client:
                health = client.get("/healthz")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json()["ok"], True)

                collected = client.post(
                    "/collect",
                    json={"service": "sd", "path": "/login?token=secret"},
                    headers={"X-Real-IP": "203.0.113.20"},
                )
                self.assertEqual(collected.status_code, 200)
                self.assertEqual(collected.json(), {"ok": True})

                bad = client.post("/collect", json={"service": "bad", "path": "/x"})
                self.assertEqual(bad.status_code, 400)

    def test_dashboard_and_stats(self):
        fake_data = {
            "total": {"visits": 3, "unique_ips": 2, "unique_paths": 2},
            "by_service": [{"service": "sd", "visits": 3}],
            "rows": [{"label": "/", "visits": 2, "unique_ips": 2, "unique_paths": 1},
                     {"label": "/login", "visits": 1, "unique_ips": 1, "unique_paths": 1}],
            "daily": [{"day": "2026-11-19", "visits": 3}],
            "max_visits": 2,
            "group": "path",
            "service": "all",
            "start": "2026-11-19T00:00:00+08:00",
            "end": "2026-11-20T00:00:00+08:00",
        }
        with patch.object(analytics_app, "open_pool_with_retry", return_value=FakePool()), \
             patch.object(analytics_app, "start_syslog", return_value=None), \
             patch.object(analytics_app.EventWriter, "start", lambda self: None), \
             patch.object(analytics_app.EventWriter, "stop", lambda self: None), \
             patch.object(analytics_app, "query_stats", return_value=fake_data):
            with TestClient(analytics_app.app) as client:
                page = client.get("/")
                self.assertEqual(page.status_code, 200)
                self.assertIn("sd / buysd 访问统计", page.text)

                stats = client.get("/api/stats?service=sd&group=ip&limit=20")
                self.assertEqual(stats.status_code, 200)
                self.assertEqual(stats.json()["total"]["visits"], 3)

                bad = client.get("/api/stats?service=nope")
                self.assertEqual(bad.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)

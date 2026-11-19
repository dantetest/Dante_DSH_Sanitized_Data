# -*- coding: utf-8 -*-
"""面板模板渲染测试（不启动服务/数据库）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))


class TestDashboardTemplate(unittest.TestCase):
    def test_render_and_escape(self):
        env = Environment(loader=FileSystemLoader(str(BASE / "templates")), autoescape=True)
        template = env.get_template("dashboard.html")
        html = template.render(
            data={
                "total": {"visits": 12, "unique_ips": 3, "unique_paths": 4},
                "by_service": [{"service": "sd", "visits": 10},
                               {"service": "buysd", "visits": 2}],
                "rows": [
                    {"label": "/", "visits": 10, "unique_ips": 3, "unique_paths": 1},
                    {"label": "/a?<x>", "visits": 2, "unique_ips": 1, "unique_paths": 1},
                ],
                "daily": [{"day": "2026-11-19", "visits": 12}],
                "max_visits": 10,
                "group": "path",
                "service": "all",
                "start": "2026-11-19T00:00:00+08:00",
                "end": "2026-11-20T00:00:00+08:00",
            },
            service="all",
            group="path",
            start_input="2026-11-19T00:00",
            end_input="2026-11-20T00:00",
            limit=50,
        )
        self.assertIn("sd / buysd 访问统计", html)
        self.assertIn("12", html)
        self.assertIn("&lt;x&gt;", html)
        self.assertNotIn("/a?<x>", html)


if __name__ == "__main__":
    unittest.main(verbosity=2)

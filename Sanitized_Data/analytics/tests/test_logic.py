# -*- coding: utf-8 -*-
"""Analytics 纯逻辑测试（不需要 Postgres / Docker）。"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from logic import (  # noqa: E402
    extract_source_ip,
    make_event,
    normalize_ip,
    normalize_path,
    normalize_service,
    parse_syslog_line,
)


class TestService(unittest.TestCase):
    def test_explicit_and_host_mapping(self):
        self.assertEqual(normalize_service("sd"), "sd")
        self.assertEqual(normalize_service("buysd"), "buysd")
        self.assertEqual(normalize_service(host="sd.blctek.com"), "sd")
        self.assertEqual(normalize_service(host="buysd.blctek.com:8443"), "buysd")
        self.assertEqual(normalize_service(host="www.sd.blctek.com"), "sd")
        self.assertIsNone(normalize_service(host="example.com"))
        self.assertIsNone(normalize_service("unknown"))


class TestSourceIp(unittest.TestCase):
    def test_x_real_ip_public(self):
        self.assertEqual(
            extract_source_ip({"X-Real-IP": "203.0.113.10"}, "127.0.0.1"),
            "203.0.113.10",
        )

    def test_x_real_ip_loopback_falls_through_to_xff(self):
        self.assertEqual(
            extract_source_ip(
                {"X-Real-IP": "127.0.0.1", "X-Forwarded-For": "203.0.113.20, 127.0.0.1"},
                "127.0.0.1",
            ),
            "203.0.113.20",
        )

    def test_xff_first_non_loopback(self):
        self.assertEqual(
            extract_source_ip(
                {"X-Forwarded-For": "127.0.0.1, 203.0.113.30, 10.0.0.1"},
                "127.0.0.1",
            ),
            "203.0.113.30",
        )

    def test_only_loopback_is_excluded(self):
        self.assertIsNone(
            extract_source_ip(
                {"X-Real-IP": "127.0.0.1", "X-Forwarded-For": "127.0.0.1, ::1"},
                "127.0.0.1",
            )
        )

    def test_remote_addr_fallback(self):
        self.assertEqual(
            extract_source_ip({"X-Forwarded-For": "-"}, "198.51.100.7"),
            "198.51.100.7",
        )

    def test_ipv6_and_port(self):
        self.assertEqual(normalize_ip("[2001:db8::1]:443"), "2001:db8::1")
        self.assertEqual(normalize_ip("203.0.113.9:12345"), "203.0.113.9")
        self.assertIsNone(normalize_ip("not-an-ip"))
        # normalize_ip 保留回环值；extract_source_ip 才负责排除回环。
        self.assertEqual(normalize_ip("127.0.0.1"), "127.0.0.1")


class TestPathAndEvent(unittest.TestCase):
    def test_normalize_path(self):
        self.assertEqual(normalize_path("/a/b?token=secret"), "/a/b")
        self.assertEqual(normalize_path("a/b"), "/a/b")
        self.assertEqual(normalize_path(""), "/")
        self.assertEqual(normalize_path("https://sd.blctek.com/x?y=1"), "/x")

    def test_make_event_uses_header_ip_and_utc(self):
        event = make_event(
            host="buysd.blctek.com",
            path="/order.html?token=secret",
            headers={"X-Real-IP": "203.0.113.11"},
            occurred_at="2026-11-19T15:56:24+08:00",
        )
        self.assertIsNotNone(event)
        assert event is not None
        self.assertEqual(event["service"], "buysd")
        self.assertEqual(event["path"], "/order.html")
        self.assertEqual(event["source_ip"], "203.0.113.11")
        self.assertEqual(
            event["occurred_at"],
            datetime(2026, 11, 19, 7, 56, 24, tzinfo=timezone.utc),
        )

    def test_bad_service_returns_none(self):
        self.assertIsNone(make_event(host="example.com", path="/"))


class TestSyslog(unittest.TestCase):
    def test_nginx_syslog_line(self):
        line = (
            "<190>Nov 19 15:56:24 host nginx: "
            "2026-11-19T15:56:24+08:00|sd.blctek.com|/login|127.0.0.1|"
            "203.0.113.5|203.0.113.5, 127.0.0.1"
        )
        event = parse_syslog_line(line)
        self.assertIsNotNone(event)
        assert event is not None
        self.assertEqual(event["service"], "sd")
        self.assertEqual(event["path"], "/login")
        self.assertEqual(event["source_ip"], "203.0.113.5")

    def test_syslog_buysd_and_unknown(self):
        line = (
            "<190>Nov 19 15:56:24 host nginx: "
            "2026-11-19T15:56:24+08:00|buysd.blctek.com|/order.html|127.0.0.1|127.0.0.1|127.0.0.1"
        )
        event = parse_syslog_line(line)
        assert event is not None
        self.assertEqual(event["service"], "buysd")
        self.assertIsNone(event["source_ip"])

    def test_bad_line(self):
        self.assertIsNone(parse_syslog_line("not a nginx access log"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

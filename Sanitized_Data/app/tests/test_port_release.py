# -*- coding: utf-8 -*-
"""停服务必须断开活动连接并释放监听端口；显式端口被占用时不许静默换端口。

对应线上事故：重启时旧进程没把 8760 还回来，新进程被 pick_port 悄悄换到 8761，
nginx 还指着 8760 → 整站 502，而 systemd 认为服务是健康的。
"""
from __future__ import annotations

import logging
import socket
import sys
import threading
import time
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]          # Sanitized_Data/
sys.path.insert(0, str(PROJECT_ROOT / "app" / "server"))

from yinzhan import app as app_mod          # noqa: E402
from yinzhan.api import serve               # noqa: E402

LOG = logging.getLogger("test.port_release")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _start_server(port: int):
    httpd = serve("127.0.0.1", port)
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05},
                              name="test-http", daemon=True)
    thread.start()
    return httpd, thread


def _wait_for(predicate, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_pick_port_strict_raises_when_busy():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen(1)
        busy = int(holder.getsockname()[1])
        with pytest.raises(app_mod.PortBusy):
            app_mod.pick_port("127.0.0.1", busy, strict=True)
        # 非 strict（桌面模式）才允许挑别的端口
        assert app_mod.pick_port("127.0.0.1", busy) != busy


def test_pick_port_returns_preferred_when_free():
    port = _free_port()
    assert app_mod.pick_port("127.0.0.1", port, strict=True) == port


def test_wait_port_release_times_out_on_busy_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen(1)
        busy = int(holder.getsockname()[1])
        started = time.monotonic()
        assert app_mod.wait_port_release("127.0.0.1", busy, timeout=0.3, interval=0.05) is False
        assert time.monotonic() - started < 3.0


def test_wait_port_release_true_when_free():
    assert app_mod.wait_port_release("127.0.0.1", _free_port(), timeout=0.5, interval=0.05) is True


def test_shutdown_releases_listening_port():
    port = _free_port()
    httpd, thread = _start_server(port)
    assert thread.is_alive()

    closed = app_mod._shutdown_server(httpd, thread, LOG)
    assert closed == 0
    assert not thread.is_alive()

    # 端口立刻可以重新绑定（没有 SO_REUSEADDR 也必须成功）
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", port))


def test_force_close_all_disconnects_keepalive_client():
    port = _free_port()
    httpd, thread = _start_server(port)
    client = socket.create_connection(("127.0.0.1", port), timeout=5)
    try:
        # HTTP/1.1 keep-alive：连上但一个字节都不发，连接会一直挂着
        assert _wait_for(lambda: httpd.active_connections() >= 1), "服务端没登记到连接"

        closed = app_mod._shutdown_server(httpd, thread, LOG)
        assert closed >= 1

        client.settimeout(3)
        try:
            assert client.recv(1024) == b""      # 服务端已断开
        except (ConnectionResetError, ConnectionAbortedError):
            pass                                  # Windows 上可能是 RST
    finally:
        client.close()
        try:
            httpd.server_close()
        except Exception:                          # noqa: BLE001
            pass


def test_second_server_on_same_port_is_rejected():
    port = _free_port()
    httpd, thread = _start_server(port)
    try:
        with pytest.raises(OSError):
            serve("127.0.0.1", port)
    finally:
        app_mod._shutdown_server(httpd, thread, LOG)

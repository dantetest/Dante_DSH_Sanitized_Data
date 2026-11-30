#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""推送后线上验收：确认 CKA 已经拉到新代码、站点换成 V5、关键接口正常。

用法：
    python -X utf8 deploy/post_deploy_check.py                      # 默认线上地址
    python -X utf8 deploy/post_deploy_check.py --base https://cka.blctek.com:8443
    python -X utf8 deploy/post_deploy_check.py --wait 300           # 最多等 5 分钟等部署生效

判定：全部 PASS 退出码 0；有任何 FAIL 退出码 1（便于脚本化/告警）。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

DEFAULT_BASE = "https://cka.blctek.com:8443"

PAGES = [
    "/", "/app", "/pricing", "/license", "/restore", "/demo", "/mcp",
    "/faq", "/docs", "/download", "/purchase", "/changelog", "/privacy",
    "/security", "/compare", "/cases", "/eula",
]
# 这些页面在 V5 里应引用 assets/v5.css（工作台是 v5wb + 自己的 style.css）
V5_CSS_PAGES = [p for p in PAGES if p != "/app"]


def fetch(base: str, path: str, timeout: int = 15):
    req = urllib.request.Request(base.rstrip("/") + path, headers={
        "User-Agent": "post-deploy-check", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def check_once(base: str) -> tuple[bool, list[str]]:
    """返回 (是否全部通过, 报告行)。"""
    lines: list[str] = []
    ok_all = True

    def add(ok: bool, text: str) -> None:
        nonlocal ok_all
        ok_all = ok_all and ok
        lines.append(("  PASS  " if ok else "  FAIL  ") + text)

    # 1) 健康检查
    try:
        st, body = fetch(base, "/api/health")
        h = json.loads(body)
        add(st == 200 and bool(h.get("ok")),
            f"/api/health  {st}  version={h.get('version')} build={h.get('build')} ocr={h.get('engine', {}).get('ocr')}")
    except Exception as e:
        add(False, f"/api/health  不可达: {type(e).__name__} {e}")
        return False, lines

    # 2) 页面可达 + V5 标记
    v5_hits = 0
    bad: list[str] = []
    for p in PAGES:
        try:
            st, body = fetch(base, p)
        except Exception as e:
            bad.append(f"{p} -> {type(e).__name__}")
            add(False, f"{p:16} 请求失败 {type(e).__name__}")
            continue
        if st != 200:
            bad.append(f"{p} -> {st}")
            add(False, f"{p:16} HTTP {st}")
            continue
        if p == "/app":
            has = "v5wb" in body
            add(has, f"{p:16} 200  v5wb={has}")
        else:
            has = "assets/v5.css" in body
            v5_hits += 1 if has else 0
            add(has, f"{p:16} 200  V5css={has}")

    add(v5_hits >= len(V5_CSS_PAGES) - 1,
        f"V5 已生效的页面 {v5_hits}/{len(V5_CSS_PAGES)}（允许 1 个例外）")

    # 3) 新增字体是否真的可访问（404 会让 V5 排版静默降级成系统字体）
    for f, label in (
        ("/fonts/MiSans-Regular.woff2", "工作台 MiSans"),
        ("/assets/functional/fonts/MiSans-Regular.woff2", "功能页 MiSans"),
        ("/assets/fonts/Inter-400.woff2", "站点 Inter"),
        ("/assets/v5.css", "V5 主样式"),
        ("/assets/site-functional.css", "站点样式"),
    ):
        try:
            req = urllib.request.Request(base.rstrip("/") + f,
                                         headers={"User-Agent": "post-deploy-check"})
            with urllib.request.urlopen(req, timeout=20) as r:
                size = int(r.headers.get("Content-Length") or 0)
                add(r.status == 200 and size > 0, f"{f:48} {r.status}  {size/1024:.0f} KB  ({label})")
        except Exception as e:
            add(False, f"{f:48} 取不到: {type(e).__name__}")

    # 4) 部署残留检查：旧页面备份不应可访问
    for p in ("/_backup_workbench_20261130-012307/index.html", "/_backup_site_20261130-020933/index.html"):
        try:
            st, _ = fetch(base, p)
            add(False, f"备份目录可访问 {p} -> {st}（不该发布）")
        except urllib.error.HTTPError as e:
            add(e.code in (403, 404), f"备份目录不可访问 {p} -> {e.code}")
        except Exception as e:
            add(False, f"备份目录检查异常 {p}: {type(e).__name__}")

    return ok_all, lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--wait", type=int, default=0, help="最多等待多少秒直到通过")
    a = ap.parse_args()

    deadline = time.time() + a.wait
    attempt = 0
    while True:
        attempt += 1
        print(f"== 第 {attempt} 次检查 {a.base} ==", flush=True)
        ok, lines = check_once(a.base)
        print("\n".join(lines), flush=True)
        if ok:
            print("\n结论：线上已是 V5 版本，验收通过。")
            return 0
        if time.time() >= deadline:
            fails = sum(1 for l in lines if l.startswith("  FAIL"))
            print(f"\n结论：{fails} 项未通过（若刚推送，可能部署还没完成；用 --wait 重试）")
            return 1
        print(f"\n尚未生效，20 秒后重试（剩余 {int(deadline - time.time())}s）\n", flush=True)
        time.sleep(20)


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""校验 /download 页静态兜底直链/版本与 latest.json 一致。

背景：/download 在 JS 正常时会用 /updates/latest.json 覆盖按钮；
但 JS 被禁用 / 脚本被拦截 / 清单接口失败时，会使用 HTML 里的静态兜底值。
发版（尤其只发单平台时）必须同步：
  - 四个文件名、四个 href、四个静态体积
  - 版本角标 dlVersion、页脚版本
  - JS catch 里的兜底版本号
本脚本用“HTML vs latest.json”逐项对比，替代人工检查。

用法：
  cd Sanitized_Data
  python deploy/check_download_page.py
  python deploy/check_download_page.py --html app/web/download.html --manifest dist_installer/latest.json

说明：Windows 与 macOS 可能不同版本（如 1.5.7 只发 Windows，macOS 仍 1.5.6），
所以逐平台与 manifest 对应字段比较，而不是要求全部同版本。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# HTML id 前缀 -> manifest assets key
ASSETS = [
    ("installer", "windows_installer"),
    ("portable", "windows_portable"),
    ("macarm", "macos_arm64"),
    ("macx64", "macos_x64"),
]


def fmt_mib(n: int) -> str:
    return f"{n / 1048576:.1f} MiB"


def attr(html: str, pattern: str, what: str, errors: list[str]) -> str | None:
    m = re.search(pattern, html)
    if not m:
        errors.append(f"未找到 {what}")
        return None
    return m.group(1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", default=str(ROOT / "app/web/download.html"))
    ap.add_argument("--manifest", default=str(ROOT / "dist_installer/latest.json"))
    args = ap.parse_args()

    html_path = Path(args.html)
    manifest_path = Path(args.manifest)
    if not html_path.is_file():
        print(f"[FAIL] 找不到 HTML: {html_path}")
        return 2
    if not manifest_path.is_file():
        print(f"[FAIL] 找不到 manifest: {manifest_path}")
        return 2

    html = html_path.read_text(encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    version = str(manifest.get("version") or "")
    assets = manifest.get("assets") or {}
    errors: list[str] = []
    rows: list[tuple[str, str, str, bool]] = []

    for prefix, key in ASSETS:
        asset = assets.get(key) or {}
        name = str(asset.get("name") or "")
        size = int(asset.get("size") or 0)
        url = str(asset.get("url") or "")
        if not name:
            errors.append(f"manifest 缺少 assets.{key}.name")
            continue

        html_name = attr(html, rf'id="{prefix}Name">([^<]+)<', f"{prefix}Name", errors)
        html_href = attr(html, rf'id="{prefix}Link" href="([^"]+)"', f"{prefix}Link", errors)
        html_size = attr(html, rf'id="{prefix}Size">([^<]+)<', f"{prefix}Size", errors)

        ok_name = html_name == name
        if not ok_name:
            errors.append(f"{prefix}Name: HTML={html_name!r} != manifest={name!r}")

        ok_href = bool(html_href) and (
            html_href.rstrip("/").endswith("/" + name) or html_href == url
        )
        if not ok_href:
            errors.append(f"{prefix}Link: HTML={html_href!r} 未指向 manifest 文件 {name!r}")

        want_size = fmt_mib(size) if size else ""
        ok_size = (html_size or "").strip() == want_size
        if not ok_size:
            errors.append(f"{prefix}Size: HTML={html_size!r} != manifest={want_size!r}")

        rows.append((prefix, name, str(html_href), ok_name and ok_href and ok_size))

    # 版本角标 / 页脚 / JS catch 兜底
    if version:
        want_v = f"v{version}"
        chip = attr(html, r'id="dlVersion">([^<]+)<', "dlVersion", errors)
        if (chip or "").strip() != want_v:
            errors.append(f"dlVersion: HTML={chip!r} != {want_v!r}")
        if f"Windows / macOS 文件脱敏软件，{want_v}。" not in html:
            errors.append(f"页脚版本不是 {want_v}")
        if f"SANITIZED_DATA {want_v} ·" not in html:
            errors.append(f"页脚公司行版本不是 {want_v}")
        if f"set('dlVersion', '{want_v}');" not in html:
            errors.append(f"JS catch 兜底版本不是 {want_v}")

    # 结构：兜底直链必须始终存在且可见
    fallback_count = html.count('href="/updates/')
    if fallback_count != 4:
        errors.append(f'兜底 href="/updates/ 数量 {fallback_count} != 4')
    if 'href="#" hidden' in html:
        errors.append('仍存在 href="#" hidden 的不可见按钮')
    if "<noscript>" not in html:
        errors.append("缺少 <noscript> 提示")

    # 输出
    print(f"HTML    : {html_path}")
    print(f"manifest: {manifest_path}  version={version}")
    print(f"{'prefix':10} {'manifest file':46} {'HTML href':46} OK")
    for prefix, name, href, ok in rows:
        print(f"{prefix:10} {name:46} {href:46} {'✓' if ok else '✗'}")

    if errors:
        print("\n[FAIL] 发现不一致：")
        for e in errors:
            print(" -", e)
        return 1
    print("\n[PASS] /download 静态兜底直链、静态体积、版本角标、页脚与最新 manifest 一致。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

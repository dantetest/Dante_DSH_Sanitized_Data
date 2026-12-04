# -*- coding: utf-8 -*-
"""SEO / GEO 首页守卫：改版后必须保留验证 meta、canonical、sitemap。

用法：
    python -X utf8 tools/check_web_geo.py
不通过时退出码 1，可在部署前执行。
"""
from __future__ import annotations
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "app" / "web"
HOME = WEB / "home.html"
REQUIRED = {
    "baidu-site-verification": 'codeva-K2WCK5V7uV',
    "google-site-verification": '6j7T8oSqibVlguEWlilMCFDSJgGcWguNThHzm9eIEfw',
    "sogou_site_verification": '5pxzi637Ro',
}
ANSWERS = [
    "what_is_two_exits.html",
    "what_is_rename_vs_redact.html",
    "what_is_ai_on_renamed.html",
    "what_is_file_upload.html",
]
def main() -> int:
    fails = []
    home = HOME.read_text(encoding="utf-8") if HOME.exists() else ""
    for name, token in REQUIRED.items():
        if name not in home or token not in home:
            fails.append(f"home.html 缺少 {name}")
    if 'rel="canonical" href="https://sd.blctek.com/"' not in home:
        fails.append("home.html 缺少首页 canonical")
    if 'name="robots"' in home and "noindex" in home.lower():
        fails.append("home.html 含 noindex")
    for fn in ANSWERS:
        p = WEB / fn
        if not p.exists():
            fails.append(f"缺少问答页 {fn}")
            continue
        if p.read_text(encoding="utf-8").count('rel="canonical"') != 1:
            fails.append(f"{fn} canonical 不是 1 个")
    sm = WEB / "sitemap.xml"
    if not sm.exists():
        fails.append("缺少 sitemap.xml")
    else:
        locs = re.findall(r"<loc>(.*?)</loc>", sm.read_text(encoding="utf-8"))
        if len(locs) < 21:
            fails.append(f"sitemap 只有 {len(locs)} 条，少于 21")
        for slug in ["what-is", "what-is/two-exits", "what-is/rename-vs-redact",
                     "what-is/ai-on-renamed", "what-is/file-upload"]:
            if f"https://sd.blctek.com/{slug}" not in locs:
                fails.append(f"sitemap 缺少 /{slug}")
    if fails:
        print("GEO GUARD: FAIL")
        for x in fails:
            print(" -", x)
        return 1
    print("GEO GUARD: PASS")
    print(" - 3 个验证 meta 均在")
    print(" - 4 个问答页齐全")
    print(" - sitemap 至少 21 条")
    return 0
if __name__ == "__main__":
    sys.exit(main())

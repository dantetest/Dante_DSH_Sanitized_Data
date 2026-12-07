# -*- coding: utf-8 -*-
"""SEO / GEO 守卫：改版后必须保留验证 meta、JSON-LD、问答页与 sitemap。

用法：
    python -X utf8 tools/check_web_geo.py
不通过时退出码 1，可在部署前执行。
"""
from __future__ import annotations
import json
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
ANSWERS = {
    "what_is_two_exits.html": "数据隐站演示页展示了",
    "what_is_rename_vs_redact.html": "换名版和涂黑版",
    "what_is_ai_on_renamed.html": "AI 在换名版上",
    "what_is_file_upload.html": "文件，会上传吗？",
}
EXTRA = {
    "what_is.html": "数据隐站是什么",
    "faq.html": "常见问题",
    "local_document_desensitization.html": "什么软件能做",
}

def has_schema(text: str) -> bool:
    m = re.search(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', text, re.S)
    if not m:
        return False
    try:
        json.loads(m.group(1))
        return True
    except Exception:
        return False

def main() -> int:
    fails = []
    home = HOME.read_text(encoding="utf-8") if HOME.exists() else ""
    for name, token in REQUIRED.items():
        if name not in home or token not in home:
            fails.append(f"home.html 缺少 {name}")
    if '<link rel="canonical" href="https://sd.blctek.com/">' not in home:
        fails.append("home.html 缺少首页 canonical")
    if 'name="robots"' in home and "noindex" in home.lower():
        fails.append("home.html 含 noindex")
    if not has_schema(home):
        fails.append("home.html 缺少合法 JSON-LD")
    for fn, q in ANSWERS.items():
        p = WEB / fn
        if not p.exists():
            fails.append(f"缺少问答页 {fn}")
            continue
        text = p.read_text(encoding="utf-8")
        if text.count('rel="canonical"') != 1:
            fails.append(f"{fn} canonical 不是 1 个")
        if q not in text:
            fails.append(f"{fn} H1 不是问题句（缺少：{q}）")
        if not has_schema(text):
            fails.append(f"{fn} 缺少合法 JSON-LD")
    for fn, token in EXTRA.items():
        p = WEB / fn
        if not p.exists():
            fails.append(f"缺少页面 {fn}")
            continue
        text = p.read_text(encoding="utf-8")
        if token not in text:
            fails.append(f"{fn} 缺少关键标题：{token}")
        if not has_schema(text):
            fails.append(f"{fn} 缺少合法 JSON-LD")
    sm = WEB / "sitemap.xml"
    if not sm.exists():
        fails.append("缺少 sitemap.xml")
    else:
        locs = re.findall(r"<loc>(.*?)</loc>", sm.read_text(encoding="utf-8"))
        if len(locs) < 22:
            fails.append(f"sitemap 只有 {len(locs)} 条，少于 22")
        for slug in ["what-is", "what-is/two-exits", "what-is/rename-vs-redact",
                     "what-is/ai-on-renamed", "what-is/file-upload",
                     "local-document-desensitization"]:
            if f"https://sd.blctek.com/{slug}" not in locs:
                fails.append(f"sitemap 缺少 /{slug}")
    if fails:
        print("GEO GUARD: FAIL")
        for x in fails:
            print(" -", x)
        return 1
    print("GEO GUARD: PASS")
    print(" - 3 个验证 meta 均在")
    print(" - 8 个页面都有合法 JSON-LD")
    print(" - 4 个问答页 H1 为问题句")
    print(" - sitemap 至少 22 条")
    return 0

if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""提交 sitemap 中的 URL 到 IndexNow（Bing/Yandex 等）。"""
from __future__ import annotations
import json, re, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "app" / "web"
KEY = "0481adf649a80ff7d8203d9a48cb0db8"
KEY_URL = "https://sd.blctek.com/" + KEY + ".txt"
HOST = "sd.blctek.com"

def main() -> int:
    locs = re.findall(r"<loc>(.*?)</loc>", (WEB / "sitemap.xml").read_text(encoding="utf-8"))
    body = json.dumps({"host": HOST, "key": KEY, "keyLocation": KEY_URL, "urlList": locs}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.indexnow.org/indexnow",
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print("HTTP", r.status, "urls", len(locs))
            return 0 if r.status in (200, 202) else 1
    except Exception as e:
        print("FAILED", e)
        return 1

if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""给 V5 静态页注入 JSON-LD。

规则：
- 每个页面一个 @graph；
- 首页：Organization + WebSite + WebPage + SoftwareApplication；
- 品牌页/问答页：WebPage + BreadcrumbList（+ SoftwareApplication 关联）；
- /faq：FAQPage（10 问）；
- 本地文档脱敏页：WebPage + BreadcrumbList + SoftwareApplication + FAQPage（5 问）。
不覆盖 demo.html 已有 schema。
"""
from __future__ import annotations
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "app" / "web"
BASE = "https://sd.blctek.com"
ORG_ID = BASE + "/#organization"
SITE_ID = BASE + "/#website"
APP_ID = BASE + "/#software"

ORG = {
    "@type": "Organization",
    "@id": ORG_ID,
    "name": "四川步络骞科技有限公司",
    "alternateName": ["数据隐站", "Sanitized_Data"],
    "url": BASE + "/",
    "logo": BASE + "/og.png",
    "description": "数据隐站 Sanitized_Data 的运营主体；产品是 Windows / macOS 本机文件脱敏软件。",
}
SITE = {
    "@type": "WebSite",
    "@id": SITE_ID,
    "url": BASE + "/",
    "name": "数据隐站 Sanitized_Data",
    "alternateName": ["Sanitized_Data", "数据隐站"],
    "publisher": {"@id": ORG_ID},
    "inLanguage": "zh-CN",
}
APP = {
    "@type": "SoftwareApplication",
    "@id": APP_ID,
    "name": "数据隐站 Sanitized_Data",
    "alternateName": "Sanitized_Data",
    "applicationCategory": "BusinessApplication",
    "operatingSystem": "Windows 10, Windows 11, macOS 11+",
    "description": "Windows / macOS 本机文件脱敏软件：合同、病历、报表、扫描件先在本机脱敏；换名版给 AI 且可本地还原，涂黑版给人且不可还原；原始文件不上传。",
    "url": BASE + "/",
    "featureList": [
        "本机识别姓名、公司、证件号、账号、地址等敏感信息",
        "统一换名并生成本机映射，可回件还原",
        "涂黑版破坏性处理，不可还原",
        "支持 PDF、Word、Excel、图片、TXT、CSV",
    ],
    "offers": {
        "@type": "Offer",
        "price": "99",
        "priceCurrency": "CNY",
        "description": "个人版首年；3 天全功能试用，具体以价格页为准",
        "url": BASE + "/pricing",
    },
    "publisher": {"@id": ORG_ID},
}

# 页面配置：文件、路径、面包屑名称、上一级
PAGES = {
    "home.html": {"url": "/", "crumb": None, "home": True},
    "what_is.html": {"url": "/what-is", "crumb": "数据隐站是什么", "parent": ("/", "首页")},
    "what_is_two_exits.html": {"url": "/what-is/two-exits", "crumb": "两个出口", "parent": ("/what-is", "数据隐站是什么")},
    "what_is_rename_vs_redact.html": {"url": "/what-is/rename-vs-redact", "crumb": "换名版与涂黑版", "parent": ("/what-is", "数据隐站是什么")},
    "what_is_ai_on_renamed.html": {"url": "/what-is/ai-on-renamed", "crumb": "AI 在换名版上能做什么", "parent": ("/what-is", "数据隐站是什么")},
    "what_is_file_upload.html": {"url": "/what-is/file-upload", "crumb": "文件会上传吗", "parent": ("/what-is", "数据隐站是什么")},
    "faq.html": {"url": "/faq", "crumb": "常见问题", "parent": ("/", "首页")},
    "local_document_desensitization.html": {"url": "/local-document-desensitization", "crumb": "本地文档脱敏", "parent": ("/", "首页"), "software": True},
}

FAQ_CATEGORY = [
    ("本地文档脱敏是什么？", "本地文档脱敏是指文件的解析、识别和脱敏处理都在本机完成，不把原始文件上传到云端。数据隐站会先在本机识别姓名、公司、证件号、账号、地址等敏感信息，再生成换名版或涂黑版。"),
    ("换名版能还原吗？", "能。换名版把敏感值替换成统一假名，映射表加密保存在本机；AI 返回后，在回件还原页用映射把假名换回真名。映射不随换名版外发。"),
    ("文件会上传吗？", "原始文件和本机脱敏处理不上传。只有你主动把换名版交给云端 AI 时，那份换名版副本才进入对话；原件和映射仍在本机。"),
    ("支持 PDF、扫描件和 Word 吗？", "支持 PDF（含扫描件 OCR）、Word .docx、Excel .xlsx / .xlsm、图片、TXT / CSV / TSV 等；扫描件先本机 OCR 再识别。老版 Office、压缩包整包和 .pptx 不在支持范围。"),
    ("和普通打码、涂黑有什么区别？", "普通打码常常只是盖一层黑框，底层文字可能还在；数据隐站的涂黑版是破坏性重写，文字层和像素一起处理，不可还原。换名版则保留语义，用于给 AI 读，并可本机还原。"),
]
FAQ_PAGE = [
    ("数据隐站是什么？", "Windows / macOS 本机文件脱敏软件：把合同、病历、报表里的姓名、证件号、账号在本机替换或涂黑，再把处理过的版本交给 AI 或对方。文件不上传；附带本地 stdio MCP（16 个工具）。"),
    ("文件会上传到服务器吗？", "不会。处理引擎只监听本机 127.0.0.1 或走本地 stdio，不发起外呼、不上传文件、不采集使用行为埋点；临时副本在退出时清理。处理链路零外呼；联网只发生在检查更新、下载更新和购买页，且不包含文件内容。"),
    ("扫描件和图片里的字能识别吗？", "能。扫描件先做离线 OCR 再走文本规则；图片做人脸、11 类证件、二维码 / 条形码、红色公章的检测，并剥离 EXIF / GPS。单页 OCR 约 2.1 秒。手写体、低分辨率、强倾斜扫描可能漏检，需要人工复核。"),
    ("能保证 100% 不漏吗？", "不能，我们也不做这种承诺。强侧脸、手写体、低分辨率扫描、遮挡、窗外景观、镜面反光都可能漏检；低置信项进「待确认」，导出前对成品复检。重要文件建议逐页复核，漏掉的用框选补漏或整图涂黑兜底。"),
    ("换名版和涂黑版有什么区别？", "换名版把敏感值换成可还原代号，版式与语义保留，适合给 AI 读；涂黑版是破坏性重写，黑条下面没有字，不可还原，适合外发。两种出口在导出前都对成品再检测，原文残留就拦下。"),
    ("换名版怎么还原？", "在回件还原页导入 AI 交回的文件，按导出时保存的映射把假名换回真名，支持 Word、Excel、PPT、PDF 文本层和图片 OCR。映射库只存本机；还原报告可能含真值，不要回传云端。"),
    ("PDF 涂黑后还能恢复吗？", "涂黑版是真删除：文本层内容被删掉后整页重写，复制粘贴拿不到原文，正常手段不能恢复。判断一个 PDF 是否真涂黑，可以复制涂黑处看是否还有字，再看文档属性与附件是否残留。"),
    ("支持哪些文件格式？", "PDF（含 OCR）、Word .docx、Excel .xlsx / .xlsm、图片、正射 TIF、TXT / CSV / TSV；OBJ / PLY / GLB / STL 只做有限清理（文本清理与 OBJ / PLY 顶点平移，不含贴图与倾斜摄影主产物）。不支持老版 Office、压缩包整包与 .pptx。"),
    ("PDF 里的附件、批注、表单会处理吗？", "默认剥离 PDF 附件、批注、表单与 JS，导出前对成品再检测，残留就告警或拦截。若显式选择保留附件，系统会写警告，保留后的内容由你负责。"),
    ("能自动识别哪些敏感信息？", "姓名、身份证号、手机号、地址、银行账号、金额、案号、病历号、快递单号、VIN、IMEI / SN、MAC / IP 等文本实体；人脸、11 类证件、二维码 / 条形码、红色公章；以及文件元数据（作者、GPS、EXIF）。本机 8 套规则包、114 条规则。"),
]

def attr(pat: str, text: str) -> str:
    m = re.search(pat, text, re.S)
    return html.unescape(m.group(1)).strip() if m else ""

def make_graph(path: Path, cfg: dict) -> dict:
    text = path.read_text(encoding="utf-8")
    url = BASE + cfg["url"]
    title = attr(r"<title[^>]*>(.*?)</title>", text)
    desc = attr(r'<meta name="description" content="([^"]*)"', text)
    graph = [ORG, SITE]
    if cfg.get("home") or cfg.get("software"):
        graph.append(APP)
    webpage = {
        "@type": "WebPage",
        "@id": url + "#webpage",
        "url": url,
        "name": title,
        "description": desc,
        "inLanguage": "zh-CN",
        "isPartOf": {"@id": SITE_ID},
        "about": {"@id": APP_ID if cfg.get("home") or cfg.get("software") else ORG_ID},
    }
    graph.append(webpage)
    if cfg.get("crumb"):
        items = [{"@type": "ListItem", "position": 1, "name": "首页", "item": BASE + "/"}]
        parent = cfg.get("parent")
        if parent and parent[0] != "/":
            items.append({"@type": "ListItem", "position": 2, "name": parent[1], "item": BASE + parent[0]})
            items.append({"@type": "ListItem", "position": 3, "name": cfg["crumb"], "item": url})
            crumb_id = url + "#breadcrumb"
            webpage["breadcrumb"] = {"@id": crumb_id}
            graph.append({"@type": "BreadcrumbList", "@id": crumb_id, "itemListElement": items})
        else:
            items.append({"@type": "ListItem", "position": 2, "name": cfg["crumb"], "item": url})
            crumb_id = url + "#breadcrumb"
            webpage["breadcrumb"] = {"@id": crumb_id}
            graph.append({"@type": "BreadcrumbList", "@id": crumb_id, "itemListElement": items})
    faqs = None
    if path.name == "faq.html":
        faqs = FAQ_PAGE
    elif path.name == "local_document_desensitization.html":
        faqs = FAQ_CATEGORY
    if faqs:
        faq_id = url + "#faq"
        qs = []
        for i, (q, a) in enumerate(faqs, 1):
            qs.append({
                "@type": "Question",
                "name": q,
                "acceptedAnswer": {"@type": "Answer", "text": a},
            })
        graph.append({
            "@type": "FAQPage",
            "@id": faq_id,
            "url": url,
            "name": title,
            "mainEntity": qs,
            "isPartOf": {"@id": SITE_ID},
        })
        webpage["mainEntity"] = {"@id": faq_id}
    return {"@context": "https://schema.org", "@graph": graph}

def main() -> int:
    count = 0
    for name, cfg in PAGES.items():
        p = WEB / name
        if not p.exists():
            print("MISSING", name)
            continue
        text = p.read_text(encoding="utf-8")
        # 移除本脚本之前注入的
        text = re.sub(r'\n<script type="application/ld\+json" data-geo-schema="auto">.*?</script>', "", text, flags=re.S)
        graph = make_graph(p, cfg)
        script = '\n<script type="application/ld+json" data-geo-schema="auto">' + json.dumps(graph, ensure_ascii=False, separators=(",", ":")) + "</script>"
        if "</head>" not in text:
            print("NO HEAD", name)
            continue
        text = text.replace("</head>", script + "\n</head>", 1)
        p.write_text(text, encoding="utf-8")
        count += 1
        print("schema", name, len(script))
    print("done", count)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

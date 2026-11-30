#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""在 Windows 上编排 macOS 打包（GitHub Actions）。

平台事实：macOS 包不能在本机交叉构建，只能由 GitHub Actions 的 macOS runner 产出。
本脚本把「推代码 → 触发 workflow → 等结果 → 下 artifact → 落地 → 校验」串成一条命令。

用法（在 Sanitized_Data 目录下）：
    python -X utf8 deploy/release_macos_ci.py --preflight
    python -X utf8 deploy/release_macos_ci.py --push --branch v1.5.5-v5 --dispatch --watch --download
    python -X utf8 deploy/release_macos_ci.py --watch-run 43467315184   # 只观察已有运行（匿名可用）

凭据：
    GH_TOKEN 环境变量，或 git credential（host=github.com）。
    需要权限：public repo 的 Actions 读取 + workflow_dispatch（classic PAT 需 repo + workflow）。

退出码：0 全部完成；2 预检不过（缺凭据/无权限）；3 构建失败；4 下载失败。
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # Sanitized_Data/
REPO = "dantetest/Dante_DSH_Sanitized_Data"
API = "https://api.github.com"
WORKFLOW_FILE = ".github/workflows/build-macos.yml"   # 本地路径 / contents API 用
WORKFLOW_REF = "build-macos.yml"                       # actions API 只认文件名或数字 id
GH_REMOTE = "github"


# ---------------------------------------------------------------- helpers
def read_version() -> str:
    text = (ROOT / "app/server/yinzhan/config.py").read_text(encoding="utf-8")
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not m:
        sys.exit("无法从 config.py 解析 VERSION")
    return m.group(1)


def git(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    p = subprocess.run(["git", *args], cwd=str(ROOT.parent), text=True, capture_output=True)
    if check and p.returncode != 0:
        sys.exit(f"git {' '.join(args)} 失败:\n{p.stderr.strip()}")
    return p


def _token_candidates() -> list[str]:
    """GCM 里可能有多个 github 条目，fill 的返回值不稳定（可能拿到已失效的 PAT）。"""
    out: list[str] = []
    env = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    if env:
        out.append(env)
    for _ in range(4):
        p = subprocess.run(["git", "credential", "fill"],
                           input="protocol=https\nhost=github.com\n\n",
                           text=True, capture_output=True, cwd=str(ROOT.parent))
        vals = dict(l.split("=", 1) for l in p.stdout.splitlines() if "=" in l)
        v = (vals.get("password") or "").strip()
        if v and v not in out:
            out.append(v)
    return out


def token(validate: bool = True) -> str | None:
    for t in _token_candidates():
        if not validate:
            return t
        try:
            call(f"{API}/user", t)          # 200 才算可用
            return t
        except urllib.error.HTTPError:
            continue
        except Exception:
            continue
    return None


def call(url: str, tok: str | None = None, method: str = "GET", body: dict | None = None,
         raw: bool = False, timeout: int = 60):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "dsh-release"}
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        payload = r.read()
        if raw:
            return r.status, payload
        if not payload:          # 204 No Content（如 workflow_dispatch）
            return r.status, {}
        return r.status, json.loads(payload.decode())


def step(name: str, ok: bool | None, detail: str = "") -> bool:
    mark = {True: "[PASS]", False: "[FAIL]", None: "[INFO]"}[ok]
    print(f"{mark} {name}" + (f"  | {detail}" if detail else ""), flush=True)
    return bool(ok)


# ---------------------------------------------------------------- stages
def preflight() -> int:
    ver = read_version()
    tok = token()
    fails = 0
    print(f"== preflight（version={ver} repo={REPO}）==")

    step("拿到 GitHub token", bool(tok), f"长度 {len(tok) if tok else 0}")
    if not tok:
        print("  → 设置 GH_TOKEN 或在凭据管理器放入有效 PAT（classic: repo + workflow）")
        fails += 1

    authed = False
    if tok:
        try:
            _, me = call(f"{API}/user", tok)
            authed = True
            step("token 有效（GET /user）", True, f"login={me.get('login')}")
        except urllib.error.HTTPError as e:
            step("token 有效（GET /user）", False, f"HTTP {e.code}")
            fails += 1
        except Exception as e:
            step("token 有效（GET /user）", False, type(e).__name__)
            fails += 1

    try:
        _, wf = call(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW_REF}", tok if authed else None)
        step("workflow 可见且 active", wf.get("state") == "active", f"id={wf.get('id')} state={wf.get('state')}")
    except Exception as e:
        step("workflow 可见", False, f"{getattr(e, 'code', type(e).__name__)}")
        fails += 1

    dry = git("push", "--dry-run", GH_REMOTE, "HEAD:refs/heads/_dsh_preflight")
    ok_push = dry.returncode == 0
    detail = "可推送" if ok_push else (dry.stderr.strip().splitlines() or [""])[-1][:120]
    step("git push 权限（dry-run）", ok_push, detail)
    if not ok_push:
        fails += 1

    # 本地 workflow 与远端 main 是否一致（不一致说明本地是更新的加固版）
    try:
        _, main_wf = call(f"{API}/repos/{REPO}/contents/{WORKFLOW_FILE}")
        import base64
        remote = base64.b64decode(main_wf["content"])
        local = (ROOT.parent / WORKFLOW_FILE).read_bytes()
        same = remote == local
        step("本地 workflow == 远端 main", None,
             "一致" if same else "不一致（本地更新；推送后会覆盖远端，属预期）")
    except Exception as e:
        step("比对远端 workflow", None, f"跳过（{getattr(e, 'code', type(e).__name__)}）")

    print(f"\n== preflight 结论: {'可以继续' if fails == 0 else f'{fails} 项阻塞'} ==")
    return 0 if fails == 0 else 2


def push(branch: str) -> int:
    p = git("push", GH_REMOTE, f"HEAD:refs/heads/{branch}")
    if p.returncode != 0:
        print(p.stderr.strip()[-600:])
        return 2
    print(f"[PASS] 已推送分支 {branch}")
    return 0


def dispatch(branch: str) -> int:
    tok = token()
    if not tok:
        print("[FAIL] 触发 workflow_dispatch 需要 token")
        return 2
    try:
        st, _ = call(f"{API}/repos/{REPO}/actions/workflows/{WORKFLOW_REF}/dispatches",
                     tok, method="POST", body={"ref": branch})
        print(f"[PASS] 已触发 workflow_dispatch（HTTP {st}）ref={branch}")
        return 0
    except urllib.error.HTTPError as e:
        print(f"[FAIL] dispatch HTTP {e.code} {e.read()[:200].decode('utf-8', 'replace')}")
        return 2


def latest_run(branch: str | None = None, run_id: int | None = None) -> dict | None:
    if run_id:
        _, d = call(f"{API}/repos/{REPO}/actions/runs/{run_id}")
        return d
    _, d = call(f"{API}/repos/{REPO}/actions/runs?per_page=10")
    runs = d.get("workflow_runs", [])
    if branch:
        runs = [r for r in runs if r.get("head_branch") == branch]
    return runs[0] if runs else None


def watch(branch: str | None = None, run_id: int | None = None, timeout_min: int = 45) -> int:
    run = latest_run(branch, run_id)
    if not run:
        print("[FAIL] 找不到匹配的运行")
        return 3
    rid = run["id"]
    print(f"[INFO] 观察 run {rid} branch={run.get('head_branch')} status={run.get('status')}")
    deadline = time.time() + timeout_min * 60
    while time.time() < deadline:
        _, cur = call(f"{API}/repos/{REPO}/actions/runs/{rid}")
        st, cc = cur.get("status"), cur.get("conclusion")
        print(f"       {time.strftime('%H:%M:%S')} status={st} conclusion={cc}", flush=True)
        if st == "completed":
            _, jobs = call(f"{API}/repos/{REPO}/actions/runs/{rid}/jobs")
            for j in jobs.get("jobs", []):
                print(f"       - {j['name']}: {j['conclusion']}  runner={j.get('runner_name')}")
            return 0 if cc == "success" else 3
        time.sleep(20)
    print("[FAIL] 观察超时")
    return 3


def _download_zip(url: str, tok: str, dest: Path) -> None:
    """流式下载 artifact；跨域重定向时去掉 Authorization（GitHub 会 302 到对象存储）。"""
    import urllib.parse

    class _StripAuth(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            new = super().redirect_request(req, fp, code, msg, headers, newurl)
            if new is not None and urllib.parse.urlsplit(newurl).hostname != "api.github.com":
                new.remove_header("Authorization")
            return new

    opener = urllib.request.build_opener(_StripAuth)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}",
                                               "Accept": "application/vnd.github+json",
                                               "User-Agent": "dsh-release"})
    dest.parent.mkdir(parents=True, exist_ok=True)
    with opener.open(req, timeout=1800) as r, open(dest, "wb") as fh:
        shutil.copyfileobj(r, fh, length=1 << 20)


def download(run_id: int | None = None, branch: str | None = None) -> int:
    tok = token()
    if not tok:
        print("[FAIL] 没有可用的 GitHub token（GCM 里的条目都无效）")
        return 4
    ver = read_version()
    run = latest_run(branch, run_id)
    if not run:
        print("[FAIL] 找不到运行")
        return 4
    rid = run["id"]
    try:
        _, d = call(f"{API}/repos/{REPO}/actions/runs/{rid}/artifacts", tok)
    except urllib.error.HTTPError as e:
        print(f"[FAIL] 列 artifact HTTP {e.code}")
        return 4
    arts = d.get("artifacts", [])
    print(f"[INFO] run {rid} artifacts: {[(a['name'], round(a['size_in_bytes']/1024/1024, 1)) for a in arts]}")
    if not arts:
        return 4

    out_dir = ROOT / "out" / "desktop" / f"macos-{ver}"
    dist_dir = ROOT / "dist_installer" / f"macos-{ver}"
    tmp_dir = ROOT / "build" / "_artifacts"
    out_dir.mkdir(parents=True, exist_ok=True)
    dist_dir.mkdir(parents=True, exist_ok=True)
    got: list[Path] = []
    for a in arts:
        if a.get("expired"):
            print(f"[FAIL] {a['name']} 已过期")
            continue
        zpath = tmp_dir / f"{a['name']}.zip"
        reuse = zpath.is_file() and abs(zpath.stat().st_size - int(a.get("size_in_bytes") or 0)) <= 1024
        try:
            if reuse:
                print(f"[INFO] 复用已下载的 {zpath.name} ({zpath.stat().st_size/1024/1024:.1f} MB)", flush=True)
            else:
                print(f"[INFO] 下载 {a['name']} …", flush=True)
                _download_zip(a["archive_download_url"], tok, zpath)
        except urllib.error.HTTPError as e:
            print(f"[FAIL] 下载 {a['name']} HTTP {e.code}")
            return 4
        with zipfile.ZipFile(zpath) as z:
            for name in z.namelist():
                if name.lower().endswith(".dmg"):
                    target = out_dir / Path(name).name
                    with z.open(name) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst, length=1 << 20)
                    got.append(target)
                    print(f"[PASS] {target.name}  {target.stat().st_size/1024/1024:.1f} MB")
    if not got:
        print("[FAIL] artifact 里没有 .dmg")
        return 4

    lines = []
    for p in sorted(got):
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{h}  {p.name}")
        shutil.copy2(p, dist_dir / p.name)
    (out_dir / "SHA256SUMS-macos.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (dist_dir / "SHA256SUMS-macos.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[PASS] 已落地 {len(got)} 个 dmg → {out_dir} 与 {dist_dir}")
    print("下一步：更新 dist_installer/latest.json 的 macos_arm64 / macos_x64（name/size/sha256 大写）")
    return 0


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--branch", default=None)
    ap.add_argument("--dispatch", action="store_true")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--watch-run", type=int, default=None)
    ap.add_argument("--run", type=int, default=None)
    a = ap.parse_args()

    if a.preflight:
        return preflight()
    if a.watch_run:
        return watch(run_id=a.watch_run)
    if a.run and a.download:
        return download(run_id=a.run)

    ver = read_version()
    branch = a.branch or f"v{ver}-v5"
    if a.push:
        rc = push(branch)
        if rc:
            return rc
    if a.dispatch:
        rc = dispatch(branch)
        if rc:
            return rc
    if a.watch:
        rc = watch(branch=branch)
        if rc:
            return rc
    if a.download:
        return download(branch=branch)
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())

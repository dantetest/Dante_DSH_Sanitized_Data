#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把数据隐站离线安装包上传到 OpenList，并原子切换 updates/latest.json。

服务器：OpenList（https://sdupdate.blctek.com:9443，目录 /updates）
发布顺序固定（与线上约定一致）：
  1. 先上传全部离线包（同名覆盖；上传后逐个校验远端大小）；
  2. 全部包校验通过后，才上传 latest.json 为 new.json；
  3. 把原有 latest.json 重命名为 latest.<修改时间>.json（备份）；
  4. 把 new.json 重命名为 latest.json。
  任何一步失败都会中止：绝不留下「新清单 + 旧包」或半截清单。

文件名通过命令行参数传入（Packages 位置参数），因此可直接用于未来版本：
  python deploy/upload_update_openlist.py --latest latest.json \
      Sanitized_Data_Setup_1.6.0_x64.exe \
      Sanitized_Data-1.6.0-win64-portable.zip \
      Sanitized_Data-1.6.0-arm64.dmg \
      Sanitized_Data-1.6.0-x64.dmg --apply

凭据：--username 默认 SanitizedDataAgent；--password 未给时读环境变量
OPENLIST_PASSWORD，再没有则交互输入（不落盘、不写进仓库）。

默认是 dry-run（只打印计划）；加 --apply 才真正上传。
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import requests
    from requests.adapters import HTTPAdapter
except ImportError:  # pragma: no cover
    print("需要 requests：python -m pip install requests", file=sys.stderr)
    raise SystemExit(2)

DEFAULT_BASE = "https://sdupdate.blctek.com:9443"
DEFAULT_USER = "SanitizedDataAgent"
DEFAULT_REMOTE_DIR = "/updates"
CN_TZ = timezone(timedelta(hours=8))

EXIT_OK = 0
EXIT_ARGS = 2
EXIT_AUTH = 3
EXIT_UPLOAD = 4
EXIT_LATEST = 5
EXIT_VERIFY = 6


class OpenListError(RuntimeError):
    pass


# ────────────────────────────── OpenList 客户端 ──────────────────────────────

class OpenList:
    def __init__(self, base: str, verify: bool = True, timeout: int = 900):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=4)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self.session.verify = verify
        self.token: str | None = None

    # ── 基础请求 ──
    def _raise_for_json(self, r: requests.Response, what: str) -> dict:
        try:
            data = r.json()
        except ValueError:
            raise OpenListError(f"{what}: 非 JSON 响应 HTTP {r.status_code}: {r.text[:200]}")
        if data.get("code") != 200:
            raise OpenListError(f"{what}: code={data.get('code')} message={data.get('message')}")
        return data

    def _json_post(self, path: str, payload: dict, timeout: int = 60) -> dict:
        r = self.session.post(self.base + path, headers=self._auth_headers(),
                              json=payload, timeout=timeout)
        return self._raise_for_json(r, path)

    def _auth_headers(self) -> dict:
        if not self.token:
            return {}
        return {"Authorization": self.token}

    # ── 登录 ──
    def login(self, username: str, password: str) -> None:
        r = self.session.post(self.base + "/api/auth/login",
                              json={"username": username, "password": password},
                              timeout=30)
        data = self._raise_for_json(r, "登录")
        token = (data.get("data") or {}).get("token")
        if not token:
            raise OpenListError("登录成功但响应里没有 token")
        self.token = token

    # ── 目录 / 文件信息 ──
    def list_dir(self, remote_dir: str) -> dict[str, dict]:
        items: dict[str, dict] = {}
        page = 1
        while True:
            try:
                data = self._json_post("/api/fs/list", {
                    "path": remote_dir, "password": "", "page": page,
                    "per_page": 200, "refresh": False,
                })
            except OpenListError as exc:
                # 目录不存在时 OpenList 返回 500 object not found —— 视为空目录
                if page == 1 and ("not found" in str(exc).lower()
                                  or "object not found" in str(exc).lower()):
                    return {}
                raise
            content = (data.get("data") or {}).get("content") or []
            for item in content:
                items[item["name"]] = item
            total = (data.get("data") or {}).get("total") or 0
            if len(content) < 200 or len(items) >= total:
                break
            page += 1
        return items

    def ensure_remote_dir(self, remote_dir: str) -> None:
        """目录不存在则创建（含多级）。根目录已存在则跳过。"""
        if remote_dir in ("", "/"):
            return
        if self.get_info(remote_dir) is not None:
            return
        self._json_post("/api/fs/mkdir", {"path": remote_dir})

    def get_info(self, remote_path: str) -> dict | None:
        """存在返回 info dict；不存在返回 None。"""
        r = self.session.post(self.base + "/api/fs/get",
                              headers={**self._auth_headers(),
                                       "Content-Type": "application/json"},
                              json={"path": remote_path, "password": ""}, timeout=60)
        try:
            data = r.json()
        except ValueError:
            raise OpenListError(f"查询 {remote_path} 失败：HTTP {r.status_code}")
        code = data.get("code")
        if code == 200:
            return data.get("data") or {}
        if code == 500:  # OpenList 对不存在对象返回 500
            return None
        if code in (401, 403):
            raise OpenListError(f"查询 {remote_path} 无权限：{data.get('message')}")
        return None

    def exists(self, remote_path: str) -> bool:
        return self.get_info(remote_path) is not None

    # ── 上传 ──
    def upload_bytes(self, remote_path: str, data: bytes) -> None:
        headers = {
            **self._auth_headers(),
            "File-Path": urllib.parse.quote(remote_path, safe="/"),
            "Content-Type": "application/octet-stream",
            "Content-Length": str(len(data)),
        }
        r = self.session.put(self.base + "/api/fs/put", headers=headers,
                             data=data, timeout=self.timeout)
        self._raise_for_json(r, f"上传 {remote_path}")

    def upload_file(self, remote_path: str, local_path: Path,
                    retries: int = 3) -> None:
        size = local_path.stat().st_size
        if size <= 0:
            raise OpenListError(f"本地文件为空：{local_path}")
        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            try:
                with local_path.open("rb") as fh:
                    reader = _ProgressReader(fh, size, local_path.name)
                    headers = {
                        **self._auth_headers(),
                        "File-Path": urllib.parse.quote(remote_path, safe="/"),
                        "Content-Type": "application/octet-stream",
                        "Content-Length": str(size),
                    }
                    r = self.session.put(self.base + "/api/fs/put",
                                         headers=headers, data=reader,
                                         timeout=(30, self.timeout))
                    if sys.stdout.isatty():
                        print()  # 进度行换行
                    self._raise_for_json(r, f"上传 {remote_path}")
                return
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt < retries:
                    print(f"  ! 上传失败（第 {attempt}/{retries} 次）：{exc}；2 秒后重试")
                    time.sleep(2)
        raise OpenListError(f"上传 {local_path.name} 失败：{last_err}")

    def rename(self, old_path: str, new_name: str) -> None:
        data = self._json_post("/api/fs/rename",
                               {"path": old_path, "name": new_name})
        if data.get("code") != 200:  # _json_post 已校验，这里兜底
            raise OpenListError(f"重命名 {old_path} -> {new_name} 失败")


class _ProgressReader:
    """给 requests 的流式文件读取器：提供长度（Content-Length）与进度显示。"""

    def __init__(self, fh, total: int, label: str):
        self.fh = fh
        self.total = total
        self.label = label
        self.read_bytes = 0
        self.t0 = time.time()
        self.tty = sys.stdout.isatty()
        self.step = 5 if self.tty else 10
        self.next_pct = 0

    def __len__(self) -> int:
        return self.total

    def read(self, size: int = -1) -> bytes:
        chunk = self.fh.read(size if size and size > 0 else 256 * 1024)
        self.read_bytes += len(chunk)
        if self.total:
            pct = self.read_bytes * 100.0 / self.total
            if pct >= self.next_pct:
                elapsed = max(0.001, time.time() - self.t0)
                speed = self.read_bytes / elapsed / 1048576
                line = (f"  {self.label}: {pct:5.1f}% "
                        f"{self.read_bytes / 1048576:7.1f}/{self.total / 1048576:.1f} MiB "
                        f"{speed:5.1f} MiB/s")
                if self.tty:
                    print("\r" + line, end="", flush=True)
                else:
                    print(line, flush=True)
                self.next_pct = int(pct // self.step + 1) * self.step
        return chunk


# ────────────────────────────── 工具函数 ──────────────────────────────

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def parse_modified(value: str | None) -> datetime | None:
    """OpenList modified 形如 2026-11-14T09:25:04.981951088Z（可能有多余小数位）。"""
    if not value:
        return None
    text = str(value).strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})", text)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + "T" + m.group(2), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def backup_name_for(info: dict | None) -> str | None:
    ts = parse_modified((info or {}).get("modified"))
    if ts is None:
        return None
    return "latest." + ts.astimezone(CN_TZ).strftime("%Y%m%d-%H%M%S") + ".json"


def human(n: int | float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def validate_args(files: list[Path], latest: Path, remote_dir: str) -> dict:
    """参数与清单一致性校验；返回清单对象。"""
    if not files:
        raise ValueError("至少提供一个离线包文件")
    if not latest.is_file():
        raise ValueError(f"latest.json 不存在：{latest}")
    if not remote_dir.startswith("/"):
        raise ValueError("--remote-dir 必须是绝对路径（以 / 开头）")
    remote_dir = remote_dir.rstrip("/") or "/"

    names = [f.name for f in files]
    lower = [n.lower() for n in names]
    if len(set(lower)) != len(lower):
        raise ValueError(f"离线包文件名重复：{names}")
    if "latest.json" in lower:
        raise ValueError("latest.json 不能作为离线包传入，请用 --latest 指定")
    for f in files:
        if not f.is_file():
            raise ValueError(f"文件不存在：{f}")
        if f.stat().st_size <= 0:
            raise ValueError(f"文件为空：{f}")
        if f.name.startswith("."):
            raise ValueError(f"不接受隐藏文件：{f.name}")

    try:
        manifest = json.loads(latest.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"latest.json 不是合法 JSON：{exc}") from exc
    if not isinstance(manifest, dict) or not manifest.get("version"):
        raise ValueError("latest.json 缺少 version")
    if not isinstance(manifest.get("assets"), dict) or not manifest["assets"]:
        raise ValueError("latest.json 缺少 assets")

    asset_names = {}
    for key, asset in manifest["assets"].items():
        name = str((asset or {}).get("name") or "")
        if not name:
            raise ValueError(f"latest.json assets.{key} 缺少 name")
        asset_names[name] = asset
    return {"manifest": manifest, "asset_names": asset_names, "names": names}


# ────────────────────────────── 主流程 ──────────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser(
        description="上传数据隐站离线包到 OpenList 并原子切换 updates/latest.json")
    ap.add_argument("files", nargs="+", type=Path, help="离线包文件（可多个；同名覆盖远端）")
    ap.add_argument("--latest", required=True, type=Path, help="要发布的 latest.json")
    ap.add_argument("--base", default=os.environ.get("OPENLIST_BASE", DEFAULT_BASE),
                    help=f"OpenList 地址（默认 {DEFAULT_BASE}）")
    ap.add_argument("--username", default=os.environ.get("OPENLIST_USERNAME", DEFAULT_USER))
    ap.add_argument("--password", default=os.environ.get("OPENLIST_PASSWORD", ""),
                    help="密码；未给则读 OPENLIST_PASSWORD 或交互输入")
    ap.add_argument("--remote-dir", default=os.environ.get("OPENLIST_REMOTE_DIR", DEFAULT_REMOTE_DIR),
                    help=f"远端目录（默认 {DEFAULT_REMOTE_DIR}）")
    ap.add_argument("--apply", action="store_true", help="真正执行（默认 dry-run）")
    ap.add_argument("--force", action="store_true", help="远端同名且大小相同也强制重传")
    ap.add_argument("--backup-name", default="", help="覆盖 latest.json 备份文件名（默认按远端修改时间）")
    ap.add_argument("--verify-public-prefix", default="",
                    help="发布后校验公网前缀，例如 https://sd.blctek.com/updates")
    ap.add_argument("--insecure", action="store_true", help="跳过 TLS 证书校验（不建议）")
    ap.add_argument("--timeout", type=int, default=1800, help="单次上传超时秒数（默认 1800）")
    ap.add_argument("--retries", type=int, default=3, help="单文件上传重试次数（默认 3）")
    ap.add_argument("--json-report", default="", help="把执行报告写入 JSON 文件")
    args = ap.parse_args()

    remote_dir = args.remote_dir.rstrip("/") or "/"
    report: dict = {
        "started_at": datetime.now(CN_TZ).isoformat(timespec="seconds"),
        "base": args.base, "remote_dir": remote_dir, "apply": args.apply,
        "packages": [], "latest": {}, "public_verify": {}, "ok": False,
    }

    # 1) 参数/清单一致性校验
    try:
        meta = validate_args(args.files, args.latest, remote_dir)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_ARGS
    manifest = meta["manifest"]
    asset_names = meta["asset_names"]
    print(f"OpenList: {args.base}  目录: {remote_dir}")
    print(f"版本: {manifest.get('version')}  tag: {manifest.get('tag', '-')}  "
          f"离线包 {len(args.files)} 个  latest.json {args.latest.stat().st_size} B")

    # 本地文件与清单一致性（大小/sha256）
    print("\n── 本地校验（清单 vs 文件） ──")
    local_sha: dict[str, str] = {}
    for f in args.files:
        sha = sha256_file(f)
        local_sha[f.name] = sha
        print(f"  {f.name:52} {human(f.stat().st_size):>10}  {sha[:16]}…")
        asset = asset_names.get(f.name)
        if asset is None:
            print(f"  ! 提醒：{f.name} 不在 latest.json assets 中（会照常上传，但清单不会引用它）")
            continue
        remote_size = int(asset.get("size") or 0)
        if remote_size and remote_size != f.stat().st_size:
            print(f"ERROR: latest.json 里 {f.name} size={remote_size} 与本地 {f.stat().st_size} 不一致",
                  file=sys.stderr)
            return EXIT_ARGS
        want = str(asset.get("sha256") or "").strip().upper()
        if want and want != sha:
            print(f"ERROR: latest.json 里 {f.name} sha256 与本地不一致\n"
                  f"  清单: {want}\n  本地: {sha}", file=sys.stderr)
            return EXIT_ARGS
    for name in asset_names:
        if name not in local_sha:
            print(f"  ! 提醒：latest.json 引用的 {name} 不在本次上传列表（将校验远端是否已有同大小文件）")

    # 2) 登录 + 列远端目录
    password = args.password or ""
    if not password:
        password = getpass.getpass(f"OpenList 密码（{args.username}）：")
    ol = OpenList(args.base, verify=not args.insecure, timeout=args.timeout)
    try:
        ol.login(args.username, password)
        if args.apply:
            ol.ensure_remote_dir(remote_dir)
        remote = ol.list_dir(remote_dir)
        if not remote:
            print(f"（远端目录为空或尚不存在：{remote_dir}）")
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: 连接/登录 OpenList 失败：{exc}", file=sys.stderr)
        return EXIT_AUTH
    print(f"\n远端目录现有 {len(remote)} 个对象：")
    for name in sorted(remote):
        it = remote[name]
        print(f"  {name:52} {human(int(it.get('size') or 0)):>10}  {it.get('modified', '')}")

    # 3) 计划
    plan: list[dict] = []
    print("\n── 上传计划 ──")
    for f in args.files:
        cur = remote.get(f.name)
        cur_size = int(cur.get("size") or 0) if cur else None
        if cur is None:
            action = "upload"
        elif cur_size != f.stat().st_size:
            action = "upload(覆盖)"
        elif args.force:
            action = "upload(强制)"
        else:
            action = "skip(远端同大小)"
        plan.append({"file": f, "name": f.name, "action": action,
                     "remote_size": cur_size, "local_size": f.stat().st_size,
                     "local_sha256": local_sha[f.name]})
        print(f"  {action:16} {f.name}  {human(f.stat().st_size)}")
    # latest 轮换计划
    latest_path = remote_dir + "/latest.json"
    new_path = remote_dir + "/new.json"
    old_info = remote.get("latest.json")
    backup_name = args.backup_name or backup_name_for(old_info)
    if backup_name is None:
        backup_name = "latest." + datetime.now(CN_TZ).strftime("%Y%m%d-%H%M%S") + ".json"
    # 避免备份重名
    candidate, n = backup_name, 2
    while candidate in remote or candidate == "latest.json":
        candidate = backup_name.replace(".json", f"-{n}.json")
        n += 1
    backup_name = candidate
    missing_assets = [a for a in asset_names if a not in {p['name'] for p in plan}
                      and not (remote.get(a) and int(remote[a].get("size") or 0) ==
                               int(asset_names[a].get("size") or 0))]
    if missing_assets:
        print(f"ERROR: latest.json 引用的这些资产既不在本次上传、远端也没有同大小文件：{missing_assets}",
              file=sys.stderr)
        return EXIT_ARGS
    print(f"  latest.json 轮换：upload -> new.json；"
          f"remote latest.json({'存在' if old_info else '不存在'}) -> {backup_name}；new.json -> latest.json")
    print(f"  manifest sha256: {hashlib.sha256(args.latest.read_bytes()).hexdigest().upper()[:16]}…")
    report["plan"] = {
        "packages": [{k: v for k, v in p.items() if k != "file"} for p in plan],
        "latest_backup_name": backup_name,
        "latest_exists": bool(old_info),
        "missing_assets": missing_assets,
    }

    # 4) dry-run 结束
    if not args.apply:
        print("\n[dry-run] 未做任何修改。确认无误后加 --apply 执行。")
        if args.json_report:
            Path(args.json_report).write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return EXIT_OK

    # 5) 上传离线包（全部成功才继续）
    print("\n── 上传离线包 ──")
    failed = False
    for item in plan:
        f: Path = item["file"]
        if item["action"].startswith("skip"):
            print(f"  跳过 {f.name}（远端已存在且大小一致）")
            report["packages"].append({**{k: v for k, v in item.items() if k != "file"},
                                       "result": "skipped"})
            continue
        remote_path = remote_dir + "/" + f.name
        print(f"  上传 {f.name} ({human(f.stat().st_size)}) ...")
        try:
            ol.upload_file(remote_path, f, retries=args.retries)
            info = ol.get_info(remote_path)
            remote_size = int((info or {}).get("size") or 0)
            if remote_size != f.stat().st_size:
                raise OpenListError(f"远端大小校验失败：{remote_size} != {f.stat().st_size}")
            print(f"  ✓ {f.name} 上传完成，远端大小 {human(remote_size)}")
            report["packages"].append({**{k: v for k, v in item.items() if k != "file"},
                                       "result": "uploaded", "verified_size": remote_size})
        except Exception as exc:  # noqa: BLE001
            print(f"  ✗ {f.name} 上传失败：{exc}", file=sys.stderr)
            report["packages"].append({**{k: v for k, v in item.items() if k != "file"},
                                       "result": "failed", "error": str(exc)})
            failed = True
            break
    if failed:
        print("\nERROR: 离线包上传未全部成功，latest.json 保持原样、未做任何轮换。",
              file=sys.stderr)
        _write_report(args.json_report, report)
        return EXIT_UPLOAD

    # 6) latest.json 轮换（先 new.json → 备份旧 → 换新）
    print("\n── 发布 latest.json ──")
    manifest_bytes = args.latest.read_bytes()
    new_remote = remote_dir + "/new.json"
    try:
        print(f"  上传 new.json ({human(len(manifest_bytes))}) ...")
        ol.upload_bytes(new_remote, manifest_bytes)
        new_info = ol.get_info(new_remote)
        if int((new_info or {}).get("size") or 0) != len(manifest_bytes):
            raise OpenListError("new.json 远端大小校验失败")
        print("  ✓ new.json 上传完成")

        if ol.get_info(latest_path) is not None:
            old = ol.get_info(latest_path) or {}
            print(f"  重命名 latest.json -> {backup_name} ...")
            ol.rename(latest_path, backup_name)
            if ol.get_info(latest_path) is not None:
                raise OpenListError("旧 latest.json 重命名后仍存在")
            bak = ol.get_info(remote_dir + "/" + backup_name)
            if not bak:
                raise OpenListError("备份文件不存在")
            print(f"  ✓ 旧清单已备份为 {backup_name}（{human(int(bak.get('size') or 0))}）")
            report["latest"]["backup_name"] = backup_name
            report["latest"]["backup_size"] = int(bak.get("size") or 0)
        else:
            print("  远端没有旧 latest.json，跳过备份重命名")

        print("  重命名 new.json -> latest.json ...")
        try:
            ol.rename(new_remote, "latest.json")
        except Exception:
            # 回滚：把备份改回 latest.json
            if report["latest"].get("backup_name"):
                try:
                    ol.rename(remote_dir + "/" + report["latest"]["backup_name"], "latest.json")
                    print("  ! 已回滚：latest.json 恢复为旧清单", file=sys.stderr)
                except Exception as exc2:  # noqa: BLE001
                    print(f"  !! 回滚失败，请人工检查：{exc2}", file=sys.stderr)
            raise
        final_info = ol.get_info(latest_path)
        final_size = int((final_info or {}).get("size") or 0)
        if final_size != len(manifest_bytes):
            raise OpenListError(f"latest.json 最终大小校验失败：{final_size} != {len(manifest_bytes)}")
        print(f"  ✓ latest.json 已切换（{human(final_size)}）")
        report["latest"].update({
            "new_size": len(manifest_bytes),
            "new_sha256": hashlib.sha256(manifest_bytes).hexdigest().upper(),
            "result": "switched",
        })
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: latest.json 发布失败：{exc}", file=sys.stderr)
        report["latest"]["result"] = "failed"
        report["latest"]["error"] = str(exc)
        _write_report(args.json_report, report)
        return EXIT_LATEST

    # 7) 远端最终快照
    try:
        final_remote = ol.list_dir(remote_dir)
        report["remote_after"] = {name: {"size": int(it.get("size") or 0),
                                         "modified": it.get("modified")}
                                  for name, it in sorted(final_remote.items())}
        print("\n远端目录（发布后）：")
        for name in sorted(report["remote_after"]):
            print(f"  {name:52} {human(report['remote_after'][name]['size']):>10}")
    except Exception as exc:  # noqa: BLE001
        report["remote_after_error"] = str(exc)
        print(f"  ! 远端快照失败：{exc}", file=sys.stderr)

    # 8) 公网校验（可选）
    if args.verify_public_prefix:
        prefix = args.verify_public_prefix.rstrip("/")
        print("\n── 公网校验 ──")
        pub = {"prefix": prefix, "checks": [], "ok": True}
        try:
            r = requests.get(prefix + "/latest.json", timeout=60)
            same = r.status_code == 200 and r.content == manifest_bytes
            pub["checks"].append({"url": prefix + "/latest.json",
                                  "status": r.status_code,
                                  "size": len(r.content),
                                  "equal_to_local": same})
            print(f"  latest.json: HTTP {r.status_code} {human(len(r.content))} "
                  f"{'一致' if same else '不一致'}")
            if not same:
                pub["ok"] = False
            for f in args.files:
                r = requests.head(prefix + "/" + urllib.parse.quote(f.name), timeout=60)
                want = f.stat().st_size
                got = int(r.headers.get("Content-Length") or 0)
                ok = r.status_code == 200 and got == want
                pub["checks"].append({"url": prefix + "/" + f.name, "status": r.status_code,
                                      "expected_size": want, "content_length": got, "ok": ok})
                print(f"  {f.name}: HTTP {r.status_code} {human(got)} "
                      f"{'一致' if ok else '不一致'}")
                if not ok:
                    pub["ok"] = False
        except Exception as exc:  # noqa: BLE001
            pub["ok"] = False
            pub["error"] = str(exc)
            print(f"  ! 公网校验失败：{exc}", file=sys.stderr)
        report["public_verify"] = pub
        if not pub["ok"]:
            print("WARN: 上传/轮换已成功，但公网校验未全部通过（可能缓存或反代未同步）",
                  file=sys.stderr)
            report["ok"] = False
            _write_report(args.json_report, report)
            return EXIT_VERIFY

    report["ok"] = True
    report["finished_at"] = datetime.now(CN_TZ).isoformat(timespec="seconds")
    _write_report(args.json_report, report)
    print(f"\n✅ 发布完成（版本 {manifest.get('version')}，{len(args.files)} 个离线包）")
    return EXIT_OK


def _write_report(path: str, report: dict) -> None:
    if not path:
        return
    path = str(Path(path).resolve())
    try:
        Path(path).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                              encoding="utf-8")
        print(f"报告已写入：{path}")
    except Exception as exc:  # noqa: BLE001
        print(f"WARN: 报告写入失败：{exc}", file=sys.stderr)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n已中断", file=sys.stderr)
        sys.exit(130)

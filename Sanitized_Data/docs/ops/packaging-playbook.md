# 打包与发布 · 执行手册（AI 可直接照做）

> **这份文件的目的**：跨会话不重复摸索。上次做过的坑都写在 §5，动手前先看一遍。
> 适用：Windows 安装包 / 绿色版 / macOS DMG / 发布登记。
> 上次核对：2026-11-30（v1.5.5 + V5 前端重建）。

---

## 0. 先看这张表（产能现实）

| 目标 | 能不能在本机（Windows）做 | 做法 |
| --- | --- | --- |
| Windows 安装包（Inno） | ✅ 能 | `desktop\build_win.ps1` |
| Windows 绿色版 ZIP | ✅ 能 | 同上脚本第 7 步自动产出 |
| macOS DMG（arm64/x64） | ❌ **不能** | 只能 ①GitHub Actions ②真 Mac 跑 `desktop/build_mac.sh` |

PyInstaller 不能跨平台出 `.app`；DMG 还要 macOS 的 `codesign` + `hdiutil`。**别在 Windows 上假装能出 mac 包。**

---

## 1. 版本号：唯一真相源

```
app/server/yinzhan/config.py     VERSION = "1.5.5"     ← 程序与 CI 都读这里
desktop/installer.iss            #define MyAppVersion "1.5.5"  ← 安装包版本
.github/workflows/build-macos.yml  grep 上面 config.py 取 APP_VERSION
```

**只换皮（无 API 变更）可以沿用旧版本号重打**，但要注意：内容变了却仍叫旧版本，会让更新检查/缓存判断失真。
对外发布建议 bump（本次未 bump，因下载页与 `latest.json` 都按 1.5.5 登记）。

bump 时要同时改：`config.py`、`installer.iss`、`app/web/changelog.html`、`dist_installer/latest.json`、下载页 `app/web/download.html`。

---

## 2. Windows：构建

### 2.1 前置（本机已具备，换机时自查）

```powershell
python -c "import PyInstaller, webview, zxingcpp, rasterio, pyproj"   # 全部需要
# PyInstaller 6.22.3 / pywebview / zxingcpp / rasterio 1.4.3 / pyproj 3.7.2 / onnxruntime / rapidocr
# Inno Setup 7：C:\Program Files\Inno Setup 7\ISCC.exe
# 磁盘：≥ 40 GB（产物约 460 MB + 中间文件）
```

### 2.2 构建（一条命令，约 15–25 分钟）

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\Sanitized_Data
powershell -ExecutionPolicy Bypass -File .\desktop\build_win.ps1
```

脚本会依次做 7 步（失败即停）：

1. 依赖检查 + 缺则 `pip install`
1.5. **keyring 校验**：`python deploy\verify_keyring.py --manifest app\server\yinzhan\licensing\public_keys.json`（不通过拒绝打包）
2. 拉 WebView2 / VC++ redist（`desktop\fetch_redist.ps1`）
3. `PyInstaller --clean --noconfirm desktop/app.spec`（onedir）
3.5. `strip_local_web.py`：**从包内 web 移除下载页/下载入口**（桌面版不该出现"下载客户端"）
4. 补 VC++ DLL + `desktop\commercial.json` + `dsh-plugin\`
5. **自检**：用包内 exe 在 18760 端口 + 临时数据目录起服务，断言 version / OCR / scanners(barcode) / keyring
6. Inno 安装包（`ISCC`，找不到就跳过并提示）
7. 绿色版 ZIP

### 2.3 产物与位置

| 产物 | 路径 | 参考大小（v1.5.5+V5） |
| --- | --- | --- |
| 绿色版目录（onedir） | `dist\Sanitized_Data\` | ~1329 文件 |
| 安装包 | `dist_installer\Sanitized_Data_Setup_<ver>_x64.exe` | 204.2 MB |
| 绿色版 ZIP | `out\desktop\Sanitized_Data-<ver>-win64-portable.zip` | 253.4 MB |

**发布前把 ZIP 也复制到 `dist_installer\`**（历史发布都从这一个目录取件）。

### 2.4 构建后必须自己验（不要只看"构建成功"）

```powershell
# A. ZIP 内容：不能有 _backup_、必须有新前端
Add-Type -AssemblyName System.IO.Compression.FileSystem
$z=[System.IO.Compression.ZipFile]::OpenRead("dist_installer\Sanitized_Data-<ver>-win64-portable.zip")
$z.Entries.Count                                                    # ~1361
($z.Entries | ? FullName -match '_backup_').Count                    # 必须 0
$z.Entries | ? FullName -match '\\web\\assets\\app\.css$' | % FullName   # 必须命中
$z.Dispose()

# B. 解压实跑（最可靠的"包能用"证据）
#    解压到临时目录 → 用 UseShellExecute=false 启动 → /api/health
#    期望：ok=true / version=<ver> / ocr=true / scanners 含 barcode / keyring_ok=true
#    并 GET /app 确认 HTML 含 v5wb（V5 新前端）

# C. 安装包 E2E（必须从 %TEMP% 跑，见 §5 坑 3）
#    装 → 查已安装 web（119 文件、0 个 _backup_）→ 启动已安装程序做健康检查 → unins000.exe 静默卸载
```

---

## 3. macOS：两条路（Windows 上出不了）

### 3.1 路径 A（推荐，无需自有 Mac）：GitHub Actions

**事实基础**（已在 GitHub API 核实，2026-11-30）：

- 仓库：`dantetest/Dante_DSH_Sanitized_Data`（**public**）
- 工作流：`.github/workflows/build-macos.yml`（仓内文件与本机一致）
- 两个 job：`macOS (arm64)` @ `macos-15`、`macOS (x64)` @ `macos-15-intel`
- 每个 job：`pip install --only-binary=:all: -r app/server/requirements.txt` + `pyinstaller pywebview` → `PyInstaller desktop/app.spec` → `codesign --force --deep --sign -`（ad-hoc）→ `hdiutil create ... UDZO` → 挂载 DMG 启动 app 跑 `../.github/scripts/smoke_check.py` → `upload-artifact`
- 触发：`workflow_dispatch`（手动）/ `push` 到 `main` / 打 `v*` 标签（tag 时还会 `action-gh-release` 挂 Release）
- 历史：**17 次运行**，最近一次 `run 43467315184`（branch `v1.5.5b`，2026-11-13）**conclusion=success** —— 即 1.5.5 的 DMG 就是这么出来的

**本机条件（2026-11-30 实测，很关键）**：

- `gh` CLI **未安装**（不要假设有，也不用装：REST 够了）
- **凭据有多个条目，`git credential fill` 可能返回失效的那个**：
  - 失效样本：`github_pat_…`（93 字符）→ `GET /user` 返回 **401**；`git push --dry-run` 返回 **128 "Invalid username or token"**
  - 可用样本：`gho_…`（40 字符，GCM 的 OAuth 凭据）→ `GET /user` **200**、仓库 `admin:true`、workflow 可见、`git push` 通过
  - 触发刷新的办法：先跑一次 `git push --dry-run github HEAD:refs/heads/_probe`，再 `git credential fill`；必要时在 GCM 里重新登录 GitHub
  - **别被 `git ls-remote github` 骗**：仓库是 public，匿名读也能成功
- SSH 不可用：`~/.ssh/id_ed25519` 存在但**未注册到 GitHub**（`Permission denied (publickey)`）
- 对照：`origin`（Gitea）推送可用，但 Gitea 没有 macOS runner，出不了 DMG
- **一条命令判死活**：`python -X utf8 deploy/release_macos_ci.py --preflight`（应全 PASS）

**API 细节（踩过）**：

- workflow 端点**只认文件名或数字 id**：`/repos/{r}/actions/workflows/build-macos.yml`；传 `.github/workflows/build-macos.yml` 会 **404**
- `POST …/dispatches` 成功返回 **204 且 body 为空**，按 JSON 解析会崩
- 分支 push **不会**触发（workflow 的 `push` 只监听 `main` 与 `v*` tag）→ 必须 `workflow_dispatch`
- artifact 列表可匿名读，**下载必须带 token**（匿名 401）

**做法（2026-11-30 已实跑验证，run `46358516576`）**：

```powershell
cd D:\DSH_DESKTOP_WORKSPACE
# 0) 预检（token / workflow / push 权限 / 本地与远端 workflow 差异）
python -X utf8 Sanitized_Data\deploy\release_macos_ci.py --preflight

# 1) 提交要构建的内容（只加产品路径，见下方"提交范围"），推专用分支
git switch -c v<ver>-v5
git add -- Sanitized_Data/app/web Sanitized_Data/desktop/app.spec Sanitized_Data/docs/ops ^
           Sanitized_Data/docs/release-guide.md Sanitized_Data/deploy/release_macos_ci.py .gitignore README.md
git commit -m "feat(ui): ..."
git push github HEAD:refs/heads/v<ver>-v5

# 2) 触发（注意：分支 push 不会自动跑，workflow 只在 push main / tag / dispatch 时跑）
python -X utf8 Sanitized_Data\deploy\release_macos_ci.py --branch v<ver>-v5 --dispatch

# 3) 观察（匿名即可；也可 --watch-run <run_id>）
python -X utf8 Sanitized_Data\deploy\release_macos_ci.py --watch-run <run_id>

# 4) 下载 + 落地 + 生成校验（需要 token）
python -X utf8 Sanitized_Data\deploy\release_macos_ci.py --run <run_id> --download
#    → out\desktop\macos-<ver>\*.dmg + SHA256SUMS-macos.txt
#    → dist_installer\macos-<ver>\ 同步一份
```

**提交范围（别整目录 `git add .`）**：仓库根有几百个临时/研究文件。只加
`Sanitized_Data/app/web`、`desktop/app.spec`、`docs/ops`、`docs/release-guide.md`、`deploy/release_macos_ci.py`、`.gitignore`、`README.md`。
`_backup_*` 已由 `.gitignore` 的通配规则 `Sanitized_Data/app/web/_backup_*/` 排除（提交后请 `git diff --cached --name-only | grep _backup_` 复核为 0）。

**体积**：web 里两套字体约 **39.7 MB** 必须一起提交，否则 CI 产出的 app 缺 MiSans、前端回退系统字体。

**落到本机的位置**（历史约定）：

```
Sanitized_Data/out/desktop/macos-<ver>/Sanitized_Data-<ver>-arm64.dmg
Sanitized_Data/out/desktop/macos-<ver>/Sanitized_Data-<ver>-x64.dmg
# 再复制一份到 dist_installer/macos-<ver>/（发布取件目录）
```

### 3.2 路径 B：有一台 Mac

```bash
cd Sanitized_Data
bash desktop/build_mac.sh     # 脚本会拒绝在非 Darwin 上跑
```

前置：macOS 11+、Xcode Command Line Tools、Python 3.12、可联网装依赖。
产物：`Sanitized_Data-<ver>-<arch>.dmg`（按 `uname -m` 只出一种）+ `SHA256SUMS-macos-<arch>.txt`；脚本自带 15 秒冒烟。

### 3.3 DMG 到手后的验收

```bash
shasum -a 256 -c SHA256SUMS-macos-<arch>.txt
hdiutil attach Sanitized_Data-<ver>-<arch>.dmg
cp -R /Volumes/Sanitized_Data/Sanitized_Data.app /Applications/
hdiutil detach /Volumes/Sanitized_Data
xattr -dr com.apple.quarantine /Applications/Sanitized_Data.app   # 未公证，必须
open /Applications/Sanitized_Data.app
sleep 15 && curl -s http://127.0.0.1:8760/api/health              # ok/version/ocr/scanners
```

ad-hoc 签名 → 用户首次需右键打开或上面那条 `xattr`。正式分发建议 Apple Developer ID + notarization。

---

## 4. 发布登记

### 4.1 `latest.json`（下载页与更新检查都读它）

字段：`version / tag / published_at / release_url / notes / assets{...}`，每个资产含 `name / url / size / sha256`（**sha256 大写**）。
键名固定：`windows_installer`、`windows_portable`、`macos_arm64`、`macos_x64`。

```powershell
# 现成工具：deploy\publish_update.py
```

### 4.2 上传到 Gitea Release（历史做法）

- 仓库：`baoluo/DSH_DESKTOP_WORKSPACE`，API：`https://git.blctek.com:8443/api/v1`
- 凭据：`git credential fill`（host=git.blctek.com:8443）
- 流程：`GET /repos/{r}/releases/tags/{tag}` → 逐个 `POST /repos/{r}/releases/{id}/assets?name=<文件名>`（multipart，字段名 `attachment`）
- 大文件用 `curl.exe -F "attachment=@<path>;type=application/octet-stream"`（`requests` 上传 250 MB 易超时）

### 4.3 上传到下载站 + 更新下载页

`https://sd.blctek.com/updates/<文件名>`；页面 `app/web/download.html` 的 `dlVersion`/链接；更新后本地 `python -X utf8 app/tests/run_all.py` 过门禁。

---

## 5. 坑（每次都有人踩，按重要性排）

1. **`app/web` 里的 `_backup_*` 会被打进包** —— 那是切换脚本留下的运行时回滚目录，内容全是旧页面，还会通过 `/_backup_*/index.html` 被访问。
   **已修**：`desktop/app.spec` 先把 web 复制到 `build/_web_stage/web` 并排除 `_backup_*`/`__pycache__` 再打包（Windows/macOS 共用，实测 120 文件、0 备份）。
   **自查**：构建后 `dist\Sanitized_Data\_internal\web` 里不能有 `_backup_`。

2. **无交互会话里 `Start-Process` 会挂死** —— 它走 ShellExecute。起 GUI/安装器/自检进程一律用：
   ```powershell
   $psi=New-Object System.Diagnostics.ProcessStartInfo
   $psi.FileName=$exe; $psi.UseShellExecute=$false
   $psi.WindowStyle=[System.Diagnostics.ProcessWindowStyle]::Hidden
   [System.Diagnostics.Process]::Start($psi)
   ```

3. **在 DSH 工作区内直接运行 Inno 安装包会 `exit code 1`（0 文件、无日志）** —— 这是**工作区 ACL 拦截**，不是安装包缺陷。
   **正确做法**：把安装包**复制到 `%TEMP%` 再执行**：

   ```powershell
   $work = "$env:TEMP\sd_setup_probe"; Remove-Item $work -Recurse -Force -EA SilentlyContinue
   New-Item -ItemType Directory -Force -Path $work | Out-Null
   Copy-Item "dist_installer\Sanitized_Data_Setup_<ver>_x64.exe" "$work\setup.exe"
   # 用 UseShellExecute=false 启动（见坑 2），/DIR 指到 temp
   ```

   2026-11-30 实测（从 `%TEMP%` 跑）：
   - 安装 **exit 0**，落地 1332 文件，日志 `Installation process succeeded`
   - 已安装 payload：`_internal\web` 119 文件、`_backup_` **0**、V5 资源齐全、`download.html` 已移除
   - 启动已安装程序：`ok=true / version=1.5.5 / ocr=true / scanners=barcode,… / keyring_ok=true`，`/app` 200 且含 `v5wb`
   - 静默卸载 `unins000.exe /VERYSILENT`：**exit 0**，目录清空（0 残留）

   **判断环境 vs 包的通用手法**：拿一个以前发布过、确认能用的旧安装包跑同样命令。若旧包也失败，先怀疑环境（路径/ACL/会话），再怀疑新包。

4. **前端改动必须重打包** —— `app/web` 是 `datas` 打进去的。改完 CSS/HTML 不重建，用户装到的还是旧 UI。

5. **字体重复 ~19 MB**：`web/fonts/`（19.2 MB，工作台用）与 `web/assets/functional/fonts/`（19.2 MB，功能页用）基本是同一套 MiSans。
   包体积因此比 V5 前多约 38.5 MB。优化方向：让 `assets/functional/style.css` 的 `@font-face` 指回 `../fonts/`（属前端改动，需回归）。

6. **绿色版不能放在含中文/非 ASCII 的路径下**：OpenCV 的 `cv::FileStorage` 打不开
   `_internal\cv2\data\haarcascade_*.xml`，**人脸检测会静默失效**（界面无报错，只是少检人脸）。
   实测：`桌面版测试_1.5.5\` 下启动 → 日志报 `Can't open file: ...haarcascade_frontalface_default.xml`；
   改到 `desktop-test-1.5.5\`（ASCII）→ 报警消失。
   → 给用户发测试包时用英文目录名；安装包默认装到 `%LOCALAPPDATA%\Programs\Sanitized_Data`（ASCII），不受影响。

7. **未签名**：没有代码签名证书 → 用户机器上 SmartScreen「未知发布者」。正式分发前准备 EV/OV 证书。

7. **发布文案纪律**：没有真正构建 + 实测之前，Release 说明里不要写「macOS 新版可用」。历史文档已明确这条。

---

## 6. 跨会话考古：怎么找"上次怎么做的"

会话库：`C:\Users\Dante\.dsh\sessions\<工区目录>\<session>\session.v4.jsonl.zstd`

**关键坑**：这些文件是 **zstd 多 frame**，一次性 `decompress()` 会报 `could not determine content size in frame header`，必须**流式**读：

```python
import zstandard as zstd
with open(path, "rb") as fh:
    text = b"".join(iter(lambda: zstd.ZstdDecompressor().stream_reader(fh).read(1 << 22), b"")).decode("utf-8", "replace")
```

搜关键词：`build-macos`、`dantetest/Dante_DSH_Sanitized_Data`、`GH_TOKEN`、`gh run download`、`actions/artifacts`、`hdiutil`、`arm64.dmg`。
（2026-11-30 实测：344 个会话里 83 个命中，其中 `session-3e722940`、`session-f878ecfe`、`session-c2bbd784` 最富。）

**凭据位置**：Windows 凭据管理器，用 `git credential fill` 取（github.com 有 username+token；git.blctek.com:8443 同）。

---

## 7. 一页速查

```powershell
# ── Windows ────────────────────────────────────────────────
cd D:\DSH_DESKTOP_WORKSPACE\Sanitized_Data
powershell -ExecutionPolicy Bypass -File .\desktop\build_win.ps1
# 产物：dist_installer\*.exe 、 out\desktop\*.zip（记得复制 zip 到 dist_installer）

# ── 验包 ───────────────────────────────────────────────────
# ZIP 条目 0 个 _backup_ → 解压 → UseShellExecute=false 启动 → /api/health
#   ok=true, version=<ver>, ocr=true, scanners 含 barcode, keyring_ok=true
#   GET /app 含 v5wb（V5 前端）

# ── macOS（需 push 触发 CI） ────────────────────────────────
git push github HEAD:refs/heads/v<ver>-v5
# 盯 https://api.github.com/repos/dantetest/Dante_DSH_Sanitized_Data/actions/runs
# 下载 artifact（需 token）→ out\desktop\macos-<ver>\ → dist_installer\macos-<ver>\

# ── 登记 ───────────────────────────────────────────────────
# latest.json（4 个资产 name/url/size/sha256，sha 大写）→ Gitea Release 上传 → sd.blctek.com/updates
```

---

## 8. 当前状态（2026-11-30）

| 平台 | 版本 | 状态 |
| --- | --- | --- |
| Windows 安装包 | 1.5.5（含 V5 前端） | 已重建并**端到端验证**：204.2 MB，`efff6ddd…`；装→跑→卸全通（1332 文件、`ok=true`、`v5wb`、卸载 0 残留）。旧包归档在 `dist_installer\_archive_v1.5.5_preV5_20261130\` |
| Windows 绿色版 | 1.5.5（含 V5 前端） | 已重建并验证：253.4 MB，`96b2da50…`；解压实跑 ok=true / v5wb |
| macOS arm64/x64 | 1.5.5（含 V5 前端） | **已由 GitHub Actions 重建并验证**：`run 46358516576`（#18，分支 `v1.5.5-v5`，2026-11-30，双 job 均 success，约 6 分钟）<br>arm64 271.7 MB `f4e03616…` / x64 253.9 MB `22ea9800…`；已落地 `out/desktop/macos-1.5.5/` 与 `dist_installer/macos-1.5.5/`（含 `SHA256SUMS-macos.txt`） |

### 2026-11-30 这次 macOS 构建的两个发现

1. **macOS 包没有跑 `strip_local_web.py`**（只有 `build_win.ps1` 跑）：所以 macOS 桌面版里仍保留「下载客户端」入口，而 Windows 包已剥离。属**既有差异**，非本次引入。若要一致：在 `build_mac.sh`/workflow 的 PyInstaller 之后加一步 `python desktop/strip_local_web.py --web-dir dist/Sanitized_Data.app/Contents/Resources/web`，再重触发构建。
2. **包内文件比工作区小几字节是正常的**：git 会做 LF 归一化（如 `index.html` 工作区 12612 B → 提交/CI 里 12382 B，差值正好等于行数 230）。别把它当损坏；校验内容请看 `v5wb`、`assets/v5.css`、`hybrid.js` 等特征而不是字节数。

# 版本发布与用户推送指南

> 适用：Windows 安装包 / 绿色版 / 源码包；macOS 另见 `docs/qa/macos-v1.2.x-status.md`。
> 当前**没有自动更新器**：用户通过 Gitea Release / 下载页手动获取新版本；这是本机隐私边界下的默认方式。

## 0. 版本号规则（2026-11-14 起，固定口径）

**版本号只跟随产品功能迭代。** 站点文案、排版、SEO 措辞、图标替换、文档修订都不提版本号，
直接合进 `main` 攒着，等下一个功能版本一起发。

| 变更 | 提版本？ | 怎么做 |
|---|---|---|
| 新功能 / 新 MCP 工具 / 行为变更 | ✅ minor（不兼容才 major） | 走完整发布流程：改 `VERSION` → 构建 → 门禁 → tag → `latest.json` → 通知 |
| 影响用户的功能修复 / 回归 | ✅ patch | 同上；只要重新出安装包就必须带新版本号 |
| 站点文案、排版、SEO、图标、文档 | ❌ | 只提交 `main`：不打 tag、不改 `VERSION`、不动 `latest.json`、不重新打包 |
| 纯服务端修复（不影响客户端产物） | ❌（默认） | 部署机 `git pull` + `systemctl restart` 即生效，版本号不动 |

例外：影响下载/升级链路或安全问题的修复，允许「只部署、不发版」；但只要重新打了安装包，
就必须带 patch 版本号——**同一个版本号不能对应两种内容**。

### 0.1 判断口径（三个问题）

1. 用户能不能感知到「功能变了」？能 → 提版本；只是「说法/样子变了」→ 不提。
2. 需要重新打安装包吗？需要 → 必须提版本号；不需要（纯服务端、纯站点）→ 不提。
3. 在动 `app/server/yinzhan/config.py` 的 `VERSION` 吗？只有发版才动它。

> 实例：v1.5.5 发布后，站点上 `v1.5.2` 遗留文案清理、页脚版本统一这类改动只提交了 `main`，
> 没有打 tag、没有改 `latest.json`、没有重新构建安装包。这些内容会随下一个功能版本一起上线。

### 0.2 版本号语义

| 变更 | 建议版本 |
|---|---|
| 兼容的新功能 / MCP 工具 / UI 能力 | minor：`1.2.x → 1.3.0` |
| 破坏兼容 / 数据格式 / 配置变更 | major：`1.x → 2.0.0` |
| 影响用户的功能修复 | patch：`1.2.1 → 1.2.2` |

## 1. 版本号与文档（先改再构建，只在发版时做）

只有真正发版时才需要同步下面这些位置；日常文案/排版改动不要动它们：

- `app/server/yinzhan/config.py` → `VERSION`
- `desktop/installer.iss` → `MyAppVersion`
- `app/web/home.html` / `mcp.html` / `download.html` / `app.js`（底部版本、下载文件名、Release 链接）
- `README.md`、`docs/install-guide.md`、`docs/support-matrix.md`
- 新建 `docs/release-notes-vX.Y.Z.md`（用户可读：新功能/修复/验证/已知限制/产物哈希）
- `docs/desktop-build.md` 补构建记录

> 版本号在 `config.py` 会进入 `/api/health`、安装包、导出回执；不要只改 UI。

## 2. 构建

在仓库根目录：

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build_win.ps1
```

产物：

- `dist_installer\Sanitized_Data_Setup_<ver>_x64.exe` — Inno Setup 安装包（含 `Sanitized_Data_MCP.exe`、`dsh-plugin/`）
- `out\desktop\Sanitized_Data-<ver>-win64-portable.zip` — 绿色版
- `dist\Sanitized_Data\` — 免打包运行目录

构建脚本会自检 `/api/health`、OCR、解析器、扫描器；失败会退出非 0。

**重要**：本机在 DSH 工作区内直接跑安装包会被历史 ACL 拦截（表现为 `exit code 1`、目标目录 0 文件、无日志）；
安装/卸载 smoke 请把安装包**复制到 `%TEMP%` 等普通目录再执行**（不是安装包缺陷）。
2026-11-30 实测：复制到 `%TEMP%` 后 `exit 0`、落地 1332 文件、日志 `Installation process succeeded`，
已安装程序 `ok=true/ocr=true/keyring_ok=true`、`/app` 含 `v5wb`，静默卸载 `exit 0` 且目录清空。

> 完整可执行流程（含 macOS 走 GitHub Actions、产物落位、发布登记、全部坑）见
> **`docs/ops/packaging-playbook.md`** —— 换会话先读它。

## 3. 源码包（如需随 Release 上传）

```powershell
# out/_make_source_bundles.py 里 VERSION 改成新版本
python -X utf8 out\_make_source_bundles.py
```

生成：

- `app\web\downloads\Sanitized_Data-<ver>-win64.zip`
- `app\web\downloads\Sanitized_Data-<ver>-linux64.tar.gz`

## 4. 发布前门禁

```powershell
python -X utf8 app\tests\run_all.py
python -X utf8 app\tests\regression.py
python -X utf8 app\tests\test_mcp_v2.py
python -X utf8 app\tests\test_dsh_plugin.py
```

建议再加：安装→启动 health→卸载 smoke；打包后的 `Sanitized_Data_MCP.exe` stdio initialize/tools/list/call。

## 5. 提交与打 tag

```powershell
git add ...
git commit -m "release(vX.Y.Z): ..."
git push origin main
git tag vX.Y.Z
git push origin refs/tags/vX.Y.Z
```

## 6. 创建 Gitea Release 并上传资产

在 https://gitea.blctek.com:8443/baoluo/DSH_DESKTOP_WORKSPACE/releases 新建 Release：

- Tag：`vX.Y.Z`
- Target：`main`
- 标题：例如 `数据隐站 vX.Y.Z · 功能说明`
- 正文：`docs/release-notes-vX.Y.Z.md` 内容
- 上传附件：
  - `Sanitized_Data_Setup_<ver>_x64.exe`
  - `Sanitized_Data-<ver>-win64-portable.zip`
  - `Sanitized_Data-<ver>-win64.zip`
  - `Sanitized_Data-<ver>-linux64.tar.gz`
  - `SHA256SUMS-vX.Y.Z.txt`（每行 `SHA256  文件名  (字节数)`）

> 当前机器上可用 `git credential fill` 取 Gitea 凭证，参考历史脚本
> `out/_release_v120.py`（按版本改 TAG/ASSETS/正文）执行 API 发布；凭证不要写进仓库。
> 也可直接用 Gitea 网页上传，避免脚本凭证问题。

## 7. 更新用户可访问的下载页

> ⚠️ 单平台发版（如 1.5.7 只发 Windows）时，Windows 与 macOS 的版本会不同；
> 必须按 `latest.json` **逐平台**同步，不能整页一刀切。

- `app/web/download.html` 的**静态兜底直链**（最容易漏）：
  - 四个 `<a id="installerLink|portableLink|macarmLink|macx64Link" href="/updates/...">`
  - 四个文件名 `installerName|portableName|macarmName|macx64Name`
  - 四个静态体积 `installerSize|portableSize|macarmSize|macx64Size`
  - 版本角标 `dlVersion`、页脚 `vX.Y.Z`、JS `catch` 里的兜底版本号
  - 含义：JS 被禁用 / 脚本被拦截 / `latest.json` 加载失败 / 右键复制链接时，用户仍拿到正确版本。
- 版本号、更新日志、README、`docs/release-notes-vX.Y.Z.md`、首页/MCP 页底部版本。
- **发版前必须跑**（HTML vs 最新 manifest 逐项对比，替代人工检查）：

```bash
cd Sanitized_Data
python deploy/check_download_page.py
```

> 长期方向：用 `/dl/win`、`/dl/mac-arm64` 这类稳定入口（服务端读 manifest 302）替代硬编码，
> 发版只需更新 manifest；在 `/dl` 上线前，先以上述检查脚本兜底。

用户打开 `/download` 就能拿到新包；这是当前的“推送”入口。

## 8. 通知用户

当前没有客户端推送通道，建议：

1. 发布 Release 后发群/IM/邮件：Release URL + 一句话更新点 + 是否需备份；
2. 说明升级方式：
   - 安装版：直接运行新安装包覆盖安装（同 AppId；数据目录 `%LOCALAPPDATA%\Sanitized_Data` 保留）；
   - 绿色版：解压新版到新目录运行，或覆盖程序目录；
   - DSH 插件：安装包内 `dsh-plugin\install.ps1 -Profile desktop`，然后**重启 DSH**；
3. 提醒未代码签名，SmartScreen 可能提示；让用户核对 `SHA256SUMS`。

## 9. 升级数据兼容

- 安装版沿用同一数据目录；升级前建议备份 `%LOCALAPPDATA%\Sanitized_Data\data`（审计/映射/成品）。
- 绿色版默认同目录 `data/`；换目录前把旧 `data/` 复制过去。
- 升级后打开 `/api/health` 确认 `version` 为新版本。

## 10. 自动更新（设计稿）

更新资产在 CKA 的部署方式见 [ops/update-deploy.md](ops/update-deploy.md)：产品自身 /updates/ 静态路由从 data/updates/ 读取，无需改 nginx。


详见 [update-check.md](impl/update-check.md)。当前尚未实现；更新源需要可匿名访问的静态清单（私有 Gitea 的 Release/API 未登录会 403）。

## 11. 旧版自动更新边界

产品当前**不联网检查更新**，符合“本机处理、不外呼”的边界。
若以后要做自动更新，建议：

- **opt-in** 的“检查更新”（只访问 Gitea Release API，用户显式开启）；
- 只下载、校验 SHA-256，再提示用户手动安装；不做静默自动安装；
- 更新检查失败不能影响主流程；
- 默认关闭，避免改变隐私承诺。

## 11. macOS

- 不能在 Windows 上交叉构建（PyInstaller 出不了 `.app`；DMG 还要 `codesign` + `hdiutil`）；
- 两条路，二选一：
  1. **GitHub Actions**（无需自有 Mac）：仓库 `dantetest/Dante_DSH_Sanitized_Data`（public），
     工作流 `.github/workflows/build-macos.yml`，job `macOS (arm64)` @ `macos-15`、`macOS (x64)` @ `macos-15-intel`；
     触发 `workflow_dispatch` / push `main` / 打 `v*` 标签；产物为 artifact（需 token 下载），落到 `out/desktop/macos-<ver>/`。
     注意：`gh` CLI 本机未装，凭据在 Windows 凭据管理器（`git credential fill` host=github.com）。
  2. **真 Mac**：`bash desktop/build_mac.sh`（脚本拒绝非 Darwin），按 `uname -m` 只出一种架构。
- 验收：挂载 DMG → `/Applications` → `xattr -dr com.apple.quarantine` → `curl /api/health`（version/ocr/scanners）→ 确认 `/app` 是 V5。
- 没有构建/实测前，Release 说明不要声称 macOS 新版可用。
- 细节、命令、坑：**`docs/ops/packaging-playbook.md` §3**。

## 12. 最小版速查（只发 Windows 安装包）

```powershell
# 1) 改版本号/发布说明
# 2) 构建
powershell -ExecutionPolicy Bypass -File desktop\build_win.ps1
# 3) 门禁
python -X utf8 app\tests\run_all.py
# 4) 提交/tag/push
git add . ; git commit -m "release(vX.Y.Z): ..." ; git push origin main
git tag vX.Y.Z ; git push origin refs/tags/vX.Y.Z
# 5) Gitea Release 上传 Setup + portable + SHA256SUMS
# 6) 更新 app/web/download.html + README
# 7) 群里发 Release 链接
```

# 发布说明 · v1.5.7（Windows 授权引导死锁修复）

- 发布日期：2026-12-10
- 版本号：**1.5.7**（Windows-only patch）
- 平台：Windows 10/11 x64（安装版 / 绿色版）**本次更新**；macOS 11+ 最新仍为 **1.5.6**（本次无 macOS 构建）

## 1. 本次对外变化

- **修复授权引导死锁**：未授权时，MCP 的 `open_sanitize_workbench` 不再被授权拦截；所有未授权提示都会附带官网下载地址
  `https://sd.blctek.com/download` 与「开始 3 天全功能试用」的操作步骤。
- **其余功能与 1.5.6 一致**：投放 / 识别 / 对照 / 交付、规则、导出与复检、回件还原、授权与审计行为均不变。
- **Windows 更新**：仍支持应用内检查更新（绿色版自替换 → 重启）；数据目录、审计 / 映射 / 成品与授权文件兼容 1.5.6。
- **macOS**：1.5.6 DMG 仍是最新版本，下载页按 manifest 展示；本次不涉及 macOS 构建。

## 2. 产物与校验值

| 文件 | 大小（字节） | SHA-256 |
|---|---:|---|
| `Sanitized_Data_Setup_1.5.7_x64.exe` | 228,651,845 | `28d3a213a8743119c74d56a6649f38ae9a0ed2c50377116efb29dea39446d4b2` |
| `Sanitized_Data-1.5.7-win64-portable.zip` | 284,663,772 | `e2db404689da9c6ba85d0b2e1e1f15fcd1ad404de10333a3d37c37c94a5ca467` |
| `Sanitized_Data-1.5.6-arm64.dmg`（macOS 最新，未变） | 282,692,382 | `6cd3558d7cc0c2b4492ff2b36643fadd268715a542562777a04a825498f174e5` |
| `Sanitized_Data-1.5.6-x64.dmg`（macOS 最新，未变） | 269,046,656 | `f78c485d9981025859121acc126b21c396a5aebd473e24e2fc6ff230caa18a94` |

> 体积与 SHA-256 以 `https://sd.blctek.com/updates/latest.json` 与上表为准；安装包未做代码签名，SmartScreen 可能提示「未知发布者」，请先核对 SHA-256。

## 3. 升级方式

- **Windows 1.5.6 → 1.5.7**：打开工作台会自动检查更新（也可点「检查更新」）→ 下载绿色版 → 自替换并重启；数据目录 `%LOCALAPPDATA%\Sanitized_Data` 保留。
  也可直接下载 1.5.7 安装包覆盖安装。
- **Windows 全新安装**：下载 `Sanitized_Data_Setup_1.5.7_x64.exe`；绿色版解压即用。
- **macOS**：最新仍是 1.5.6，下载对应架构 DMG 覆盖安装即可。

## 4. 已知限制（与 1.5.6 相同）

- 未做代码签名（Windows SmartScreen / macOS 首次打开需手动放行）。
- macOS 不自动替换应用，仅提供 DMG 手动升级。
- 大文件（>150 页 / 数千实体）后处理可能较慢，建议拆分处理；低质量扫描/手写仍有漏检可能。
- 引擎全程本机处理、零外呼；更新检查只读取公开静态清单（用户触发或启动时）。

## 5. 下载页说明（本版同时修复）

`/download` 的静态兜底直链（JS 被禁用 / 清单接口失败时使用）已同步到各平台当前最新版本：
Windows → 1.5.7，macOS → 1.5.6。发版流程新增 `deploy/check_download_page.py` 校验，避免再次出现“页面角标/按钮写 1.5.6、实际最新是 1.5.7”的问题。

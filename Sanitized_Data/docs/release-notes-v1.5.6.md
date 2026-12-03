# 发布说明 · v1.5.6（V5 深色前端 · 安装包正式版）

- 发布日期：2026-12-04
- 版本号：**1.5.6**（patch；承接 2026-11-30 的 1.5.5 V5 重建内容，补正式版本号以便更新器识别）
- 平台：Windows 10/11 x64（安装版 / 绿色版）· macOS 11+（arm64 / x64 DMG）

## 1. 本次对外变化

- **V5 深色前端**随安装包正式发布：官网页面与工作台统一深色设计（V5），桌面端打开即是新界面。
- **功能与引擎不变**：投放 / 识别 / 对照 / 交付流程、检测规则、导出与复检、回件还原、授权与审计行为与 1.5.5 一致。
- **更新链路**：Windows 支持应用内检查更新（下载绿色版 zip → 自替换 → 重启，数据目录保留）；macOS 只提供 DMG 手动覆盖安装。
- 数据兼容：沿用同一数据目录（审计 / 映射 / 成品 / 授权文件），1.5.5 用户可直接升级。

## 2. 产物与校验值

| 文件 | 大小（字节） | SHA-256 |
|---|---:|---|
| `Sanitized_Data_Setup_1.5.6_x64.exe` | {{EXE_SIZE}} | `{{EXE_SHA256}}` |
| `Sanitized_Data-1.5.6-win64-portable.zip` | {{ZIP_SIZE}} | `{{ZIP_SHA256}}` |
| `Sanitized_Data-1.5.6-arm64.dmg` | {{ARM_SIZE}} | `{{ARM_SHA256}}` |
| `Sanitized_Data-1.5.6-x64.dmg` | {{X64_SIZE}} | `{{X64_SHA256}}` |

> 体积与 SHA-256 以本表为准；安装包未做代码签名，SmartScreen 可能提示「未知发布者」，请先核对 SHA-256。

## 3. 升级方式

- **Windows 1.5.5 → 1.5.6**：打开工作台会自动检查更新（也可点「检查更新」）→ 发现新版本 → 下载 → 自动替换并重启；数据目录 `%LOCALAPPDATA%\Sanitized_Data` 保留。安装版用户也可直接下载 1.5.6 安装包覆盖安装。
- **Windows 全新安装**：下载 `Sanitized_Data_Setup_1.5.6_x64.exe`；绿色版解压即用。
- **macOS**：下载对应架构 DMG → 打开 → 把 `Sanitized_Data.app` 拖入「应用程序」覆盖安装（程序不会自动替换 .app）。
- 升级前建议备份数据目录（审计 / 映射 / 成品）。

## 4. 验证记录

- Windows 构建：`desktop/build_win.ps1`（PyInstaller 6.22.3 + Inno Setup 7），包内自检 `version=1.5.6 / ocr=true / keyring_ok=true / /app 含 v5wb`。
- macOS：GitHub Actions 双架构构建（macos-15 / macos-15-intel），CI 内挂载 DMG 冒烟（`/api/health` + `/app` v5wb）。
- 回归门禁：`python -X utf8 app/tests/run_all.py` → **47/47 套件全部通过**（与 1.5.5 V5 重建相同基线）。
- 更新链路：已在旧 1.5.5 客户端验证 `/api/update/check` 能识别 1.5.6（`available=true`），Windows 自动更新走绿色版自替换。

## 5. 已知限制（与 1.5.5 相同）

- 未做代码签名（Windows SmartScreen / macOS 首次打开需手动放行）。
- macOS 不自动替换应用，仅提供 DMG 手动升级。
- 大文件（>150 页 / 数千实体）后处理可能较慢，建议拆分处理；低质量扫描/手写仍有漏检可能。
- 引擎全程本机处理、零外呼；更新检查只读取公开静态清单（用户触发或启动时）。

# DSH_DESKTOP_WORKSPACE

工作区入口。产品代码在 `Sanitized_Data/`。

## 打包 / 发布

**先读**：`Sanitized_Data/docs/ops/packaging-playbook.md`（Windows 安装包 / 绿色版 / macOS DMG 的完整流程、产物位置、坑与验收）。

配套：
- `Sanitized_Data/docs/release-guide.md` —— 版本号规则、门禁、Gitea Release、下载页更新
- `.github/workflows/build-macos.yml` —— macOS 双架构 CI（GitHub Actions）
- `Sanitized_Data/desktop/` —— `build_win.ps1`、`build_mac.sh`、`app.spec`、`installer.iss`

三条最容易忘的：

1. macOS 包**只能**在 GitHub Actions 或真 Mac 上出，Windows 上做不了。
2. 在 DSH 工作区里直接跑 Inno 安装包会 `exit 1` —— 复制到 `%TEMP%` 再跑。
3. `app/web` 会内嵌进安装包：改完前端必须重打包，且 `_backup_*` 已被 spec 排除，别再打进去。

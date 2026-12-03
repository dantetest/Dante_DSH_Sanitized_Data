# 离线安装包上传 · OpenList /updates 发布手册

> 工具：`Sanitized_Data/deploy/upload_update_openlist.py`
> 目标：**OpenList** `https://sdupdate.blctek.com:9443`，目录 `/updates`
> 用途：把新版离线包（Windows 安装版/绿色版、macOS DMG）上传，并按固定顺序原子切换 `latest.json`。
> 实测（2026-12-04）：公网 `https://sd.blctek.com/updates/*` 与 `https://cka.blctek.com:8443/updates/*` 的内容都来自该 OpenList 目录（三个入口 byte 一致）；**上传即发布**。

---

## 1. 发布顺序（工具已内置，不要手工跳步）

1. 上传全部离线包（同名覆盖），逐个校验远端大小 == 本地大小；
2. 全部通过后，把本地 `latest.json` 上传为远端 `new.json`；
3. 把远端原 `latest.json` 重命名为 `latest.<修改时间>.json`（备份）；
4. 把 `new.json` 重命名为 `latest.json`。

任何一步失败：**立刻中止且不回退已上传的包**；若旧清单已备份但最终切换失败，工具会自动把备份改回 `latest.json`（防「半发布」）。

---

## 2. 依赖与凭据

- Python 3.10+，`requests`（本机已装）。
- 凭据不写进仓库，用环境变量或交互输入：
  - 用户名默认 `SanitizedDataAgent`，可用 `--username` 覆盖；
  - 密码：`--password` > `OPENLIST_PASSWORD` 环境变量 > 交互输入。

```powershell
# PowerShell 示例（当前会话）
$env:OPENLIST_PASSWORD = "<密码>"
```

---

## 3. 用法

工作目录：`D:\DSH_DESKTOP_WORKSPACE\Sanitized_Data`

### 3.1 先 dry-run（默认行为，不改任何东西）

```powershell
python -X utf8 deploy\upload_update_openlist.py --latest <最新 latest.json> `
  <包1> <包2> <包3> <包4>
```

会打印：本地清单校验（size/sha256）、远端目录现状、每个包的动作（upload/覆盖/skip）、`latest.json` 轮换计划与新备份文件名。

### 3.2 确认后执行

```powershell
python -X utf8 deploy\upload_update_openlist.py --latest <最新 latest.json> `
  <包1> <包2> <包3> <包4> `
  --verify-public-prefix https://sd.blctek.com/updates `
  --apply --json-report ..\out\upload-report.json
```

未来版本示例（v1.6.0）：

```powershell
python -X utf8 deploy\upload_update_openlist.py `
  --latest dist_installer\latest.json `
  dist_installer\Sanitized_Data_Setup_1.6.0_x64.exe `
  dist_installer\Sanitized_Data-1.6.0-win64-portable.zip `
  dist_installer\macos-1.6.0\Sanitized_Data-1.6.0-arm64.dmg `
  dist_installer\macos-1.6.0\Sanitized_Data-1.6.0-x64.dmg `
  --verify-public-prefix https://sd.blctek.com/updates `
  --apply --json-report out\upload-1.6.0.json
```

---

## 4. 参数

| 参数 | 说明 |
|---|---|
| `files`（位置参数） | 离线包路径，可多个；远端用**文件名**（同名覆盖）。文件名即参数，未来版本直接替换 |
| `--latest PATH` | 要发布的 `latest.json`（必填） |
| `--apply` | 真正执行；**不加是 dry-run** |
| `--base` | OpenList 地址，默认 `https://sdupdate.blctek.com:9443` |
| `--username` / `--password` | 账号；密码建议用 `OPENLIST_PASSWORD` 环境变量 |
| `--remote-dir` | 远端目录，默认 `/updates` |
| `--force` | 远端同名且大小相同也强制重传 |
| `--backup-name` | 自定义旧清单备份名（默认按远端 modified 时间生成） |
| `--verify-public-prefix` | 发布后校验公网（`/updates` 前缀），建议写 `https://sd.blctek.com/updates` |
| `--insecure` | 跳过 TLS 校验（不建议；当前证书为 Let's Encrypt，正常校验可用） |
| `--timeout` / `--retries` | 单文件上传超时（默认 1800s）/ 重试次数（默认 3） |
| `--json-report PATH` | 输出执行报告 JSON（含每个包结果、备份名、公网校验） |

退出码：`0` 成功；`2` 参数/清单不一致；`3` 登录/连接失败；`4` 离线包上传失败（清单未动）；`5` 清单轮换失败（已尝试回滚）；`6` 公网校验失败（已上传，需查缓存/反代）。

---

## 5. 工具会做的安全校验

- 离线包：存在、非空、文件名不重复、不以 `latest.json` 命名、不是隐藏文件；
- `latest.json`：合法 JSON、有 `version`/`assets`；
- **清单与文件一致性**：清单里每个 asset 的 `size`/`sha256` 必须与本次文件一致；清单引用的资产必须「本次上传」或「远端已有同大小文件」，否则直接拒绝发布；
- 上传后逐个 `fs/get` 校验远端大小；
- 轮换备份名默认 `latest.<远端修改时间，Asia/Shanghai>.json`（与历史 `latest.20261113-232200.json` 命名一致），重名自动追加 `-2`、`-3`。

---

## 6. 发布后验证

```powershell
# 1) 公网清单与新版本一致
curl.exe -s https://sd.blctek.com/updates/latest.json

# 2) 四个资产大小
curl.exe -sI https://sd.blctek.com/updates/<文件名> | findstr Content-Length

# 3) 下载页
#    浏览器打开 https://sd.blctek.com/download （应显示新版大小/SHA-256）
```

工具加 `--verify-public-prefix https://sd.blctek.com/updates` 时会自动做 1)、2) 两项并写进报告。

---

## 7. 回滚

1. 远端 `latest.json` 改名为 `latest.<时间>.json`（或删除），把需要的备份 `latest.<旧时间>.json` 改回 `latest.json`；
2. 旧离线包若已被同名覆盖，需要从 Gitea Release 或本地归档重新上传旧文件（本工具不支持回滚包，只能重新放正确的包）。

> OpenList 的改名：`POST /api/fs/rename`，`{"path": "/updates/latest.json", "name": "latest.xxx.json"}`。

---

## 8. 已验证记录

- 2026-12-04 隔离目录自测：首次发布（目录自动创建）、二次发布（旧 `latest.json` 自动备份为 `latest.20261204-003256.json` 后切换）、包大小校验、失败中止逻辑均通过；测试目录已清理。
- **2026-12-04 生产发布（v1.5.5 V5 重建批）**：
  - 上传 4 个离线包（exe 204.2 MB / zip 253.4 MB / arm64 dmg 271.7 MB / x64 dmg 253.9 MB），逐个校验远端大小通过；
  - 旧 `latest.json` 备份为 `latest.20261114-172504.json`，新清单切换成功；
  - 公网校验（`https://sd.blctek.com/updates`）：`latest.json` 与 4 个资产大小、SHA-256 全部一致；下载页显示新的大小/SHA-256；
  - 报告：`_prodtest_20261203/openlist_upload_report.json`（本机测试目录）。

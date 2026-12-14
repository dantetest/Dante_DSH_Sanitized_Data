# macOS Apple 签名 + 公证 · 办理与落地方案（2026-12-14）

> 目标：把 macOS DMG 从「ad-hoc 签名、未公证」升级为 **Developer ID 签名 + Apple 公证（notarized + stapled）**，
> 让客户从浏览器下载后**双击即开、不再出现「未打开 / Apple 无法验证」**。
> 费用：**Apple Developer Program ¥688/年**（中国大陆）；公证不额外收费。证据见文末官方链接。

---

## 0. 总览：谁做什么

| 步骤 | 谁 | 大约耗时 |
|---|---|---|
| 1. 注册 Apple Developer Program（个人或组织） | 你（需要 Apple ID、付款、身份/公司资料） | 个人 1–3 天；组织 1–2 周（D-U-N-S） |
| 2. 创建 `Developer ID Application` 证书并导出 `.p12` | 你（在 Mac 上）或按本文命令生成 CSR | 30–60 分钟 |
| 3. 创建 App Store Connect API Key（`.p8`） | 你（网页点几下） | 10 分钟 |
| 4. 把 7 个值写进 GitHub Actions Secrets | 你（**不要把密码/私钥发聊天里**） | 10 分钟 |
| 5. 改 CI（签名/公证/装订/验证）+ DMG 加 Applications 快捷方式与说明 | 我（已准备，见 §5） | 约 1 小时（含跑包） |
| 6. 重建并发布 macOS DMG、更新 manifest/下载页 | 我 | 约 1 小时 |
| 7. 干净 Mac 验证（浏览器下载 → 双击） | 你/客户/一台干净 Mac | 10 分钟 |

> 你只需要完成 **1–4**；5–7 我来做。账号和证书必须由你注册/持有（涉及付款与实名），我无法代办。

---

## 1. 注册 Apple Developer Program

入口：<https://developer.apple.com/programs/enroll/>（中国大陆也可用「Apple Developer」App 注册/续订，¥688/年，自动续期，可取消）。

### 1.1 先选主体：个人 vs 组织

| | 个人（Individual） | 组织（Organization） |
|---|---|---|
| 速度 | **快，约 1–3 天** | 慢，需 **D-U-N-S 编号**，约 1–2 周 |
| 需要材料 | Apple ID（开 2FA）、身份证/护照实名、信用卡 | 营业执照、公司英文名/地址、D-U-N-S、公司网站、企业邮箱、可能电话核验 |
| 签名显示 | `Developer ID Application: <你的姓名> (TeamID)` | `Developer ID Application: <公司英文名> (TeamID)` |
| 适合 | 先快速解决、个人/小客户 | **律所/医院/企业客户**，显示公司主体更可信 |
| 费用 | ¥688/年 | ¥688/年（相同） |
| 后续切换 | 可另行注册组织账号 | — |

**建议**：
- 如果要长期做 B 端（律所/医院/企业）→ 走**组织**，先立刻查/申请 D-U-N-S（免费，D&B 官方查询：<https://www.dnb.com/duns-number/lookup.html> 或 Apple 注册流程里申请）。
- 如果现在客户已经卡住、想尽快出“无警告”包 → 可先**个人**（1–3 天），后面再评估组织账号；两者都能通过公证。
- 注意：Apple ID 必须开启双重认证；公司主体名称要与营业执照一致（英文名建议与 D-U-N-S 记录一致）。

### 1.2 组织注册要点（四川步络骞科技有限公司）

- 公司英文名/地址：按营业执照翻译，建议与 D-U-N-S 记录一致；网站填 `https://sd.blctek.com`；联系人邮箱建议用公司域名（如 `contact@blctek.com`）。
- D-U-N-S 免费；如果查不到，Apple 注册流程里可提交 D-U-N-S 申请（由 Dun & Bradstreet 处理，可能 5–14 天）。
- 联系人会收到 Apple 电话/邮件核验（注意接听）；通过后收到欢迎邮件，可进入 Apple Developer 后台。
- 注册后记下 **Team ID**（10 位，Membership details 页面）。

---

## 2. 创建 `Developer ID Application` 证书（导出 .p12）

需要一台 Mac（钥匙串访问 + Xcode 或仅钥匙串）。

### 方式 A：Xcode（最简单）

1. 打开 Xcode → Settings → Accounts → 登录 Apple ID（该账号需已加入 Developer Program）。
2. 选中团队 → Manage Certificates… → 左下 `+` → **Developer ID Application**。
3. 打开「钥匙串访问」→ 登录 → 我的证书 → 找到 `Developer ID Application: …`，右键 → **导出…** → 存为 `developerID_application.p12`，设置一个强密码（记下来，稍后填 `MACOS_CERT_PASSWORD`）。

### 方式 B：网页 + 钥匙串（不装 Xcode）

1. 打开「钥匙串访问」→ 菜单「证书助理」→「从证书颁发机构请求证书…」→ 存到磁盘（生成 `.certSigningRequest` / CSR）。
2. 登录 <https://developer.apple.com/account/resources/certificates/list> → `+` → 选 **Developer ID Application** → 选 Continue → 上传 CSR → 下载 `.cer`。
3. 双击 `.cer` 导入「登录」钥匙串；在「我的证书」里右键该证书 → 导出 `.p12`（设密码）。

> 证书有效期约 1 年（与会员一致）；到期前 Apple 会提醒，重新签发即可（Team ID 不变，客户无需重装）。

---

## 3. 创建 App Store Connect API Key（给 `notarytool` 用）

1. 登录 <https://appstoreconnect.apple.com> → **Users and Access** → **Integrations**（或 Keys）→ **App Store Connect API** → Team Keys → `+`。
2. 名称随意（如 `SanitizedData Notary`），权限选 **App Manager**（或 Admin）。
3. 创建后下载 `AuthKey_XXXXXXXXXX.p8`（**只能下载一次**，妥善保存）。
4. 记下 **Key ID**（8–10 位）和 **Issuer ID**（UUID 样式）。

> 也可用 Apple ID + App 专用密码的 `notarytool store-credentials` 方式，但 API Key 更适合 CI；本方案用 API Key。

---

## 4. 配置 GitHub Actions Secrets

仓库：`dantetest/Dante_DSH_Sanitized_Data` → Settings → Secrets and variables → Actions → New repository secret。

| Secret 名 | 值 | 说明 |
|---|---|---|
| `MACOS_CERT_P12_BASE64` | `developerID_application.p12` 的 Base64（**单行**） | 证书 + 私钥 |
| `MACOS_CERT_PASSWORD` | 导出 .p12 时设的密码 | |
| `MACOS_KEYCHAIN_PASSWORD` | 随机串（如 `openssl rand -base64 24`） | CI 临时 keychain 密码，仅本次用 |
| `MACOS_SIGN_IDENTITY` | `Developer ID Application: 你的名字或公司英文名 (TEAMID)` | 建议填完整名称；不填则 CI 自动找第一个 Developer ID Application |
| `ASC_KEY_ID` | API Key 的 Key ID | |
| `ASC_ISSUER_ID` | API Key 的 Issuer ID | |
| `ASC_KEY_P8_BASE64` | `AuthKey_XXXXXXXXXX.p8` 的 Base64（**单行**） | |

Base64 生成方式（任选）：

```powershell
# Windows PowerShell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\path\developerID_application.p12")) | Set-Clipboard
[Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\path\AuthKey_XXXXXXXXXX.p8")) | Set-Clipboard
```

```bash
# macOS / Linux
base64 -i developerID_application.p12 | tr -d '\n' | pbcopy
base64 -i AuthKey_XXXXXXXXXX.p8 | tr -d '\n' | pbcopy
```

安全要求：
- 证书、密码、API Key 只放 GitHub Secrets（或密码管理器）；**不进仓库、不发微信/聊天明文**。
- 如果担心泄漏：创建后只授权该仓库，定期轮换 API Key；证书丢失可在 Apple 后台吊销重签。
- 不要把这些值写进 `.env`、脚本、Issue 或 PR。

> 配好后告诉我（或告诉我“secrets 已配”），我就可以跑签名/公证构建。

---

## 5. 我这边会改什么（拿到 Secrets 后执行）

1. **`.github/workflows/build-macos.yml`**（arm64 + x64 双架构）：
   - 检测 `MACOS_CERT_P12_BASE64` 是否配置：
     - 有 → 导入临时 keychain → 用 Developer ID Application 签名（`--options runtime --timestamp`，先签嵌套的 `Sanitized_Data` / `Sanitized_Data_MCP`，再 `--deep` 签整包）→ `codesign --verify --deep --strict`；
     - 无 → 保持现有 ad-hoc 签名（测试包不阻塞）。
   - **DMG 改进**：staging 目录 = `Sanitized_Data.app` + `Applications` 符号链接 + `首次打开说明.txt`；签名 DMG（有证书时）。
   - **公证**：`xcrun notarytool submit --key AuthKey.p8 --key-id --issuer --wait` → 失败自动拉 `notarytool log`；成功 `xcrun stapler staple` + `validate`；
   - **验证**：`spctl -a -vv`（DMG 与挂载后的 App 应 `accepted` / `Notarized Developer ID`）、`codesign -dv` 打印 Authority/Runtime；CI 内置冒烟继续跑。
   - 清理临时 keychain。
2. **版本/发布**：
   - 若 macOS 与 Windows 不同步：建议下一版统一为 **1.5.8**（Windows + macOS，避免 1.5.7 已发 Windows 的历史歧义）；或 mac-only 1.5.8（manifest 混版，按现有模式）。
   - 重新构建 Windows 1.5.8（如需统一）/ macOS 1.5.8 → 上传 OpenList → 更新 `latest.json` → 下载页同步 → `deploy/check_download_page.py` 校验 → 线上验收。
3. **文档/页面**：
   - `/download`、FAQ、README 更新为“已公证，双击即开”；保留旧版 `xattr` 指引作为老 DMG 兜底。
   - 更新 `docs/ops/macos-gatekeeper-notarization.md` 状态与 `docs/qa` 记录。
4. **干净 Mac 验证**：
   - 浏览器/微信下载 DMG → 挂载 → 拖入 Applications → 双击：不应出现「未打开 / Apple 无法验证」；System Settings → Privacy & Security 不应出现被阻止记录；`xattr -l` 无 quarantine 或即便有也放行；
   - 若出现「已损坏」：`notarytool log` 里查嵌套签名/ hardened runtime 问题，修 CI 后重跑。

---

## 6. 时间与费用

| 项 | 费用 | 时间 |
|---|---|---|
| Apple Developer Program（个人或组织） | **¥688/年**（自动续期，可取消） | 个人 1–3 天；组织 1–2 周（D-U-N-S 为主） |
| Developer ID 证书 + API Key | 0 | 约 1 小时 |
| CI 改造 + 首次签名/公证构建 | 0 | 约 1–2 小时（含 GitHub Actions 排队/构建 ~15–25 分钟、公证 ~2–15 分钟） |
| 每次发版公证 | 0 | 每架构 ~2–15 分钟（CI 自动） |

---

## 7. 常见问题

- **D-U-N-S 查不到/要等**：Apple 注册页面可勾选“我没有 D-U-N-S”并提交申请；D&B 审核可能 5–14 天。赶时间先个人账号。
- **组织名和证书显示**：证书/签名中的 `(TEAMID)` 必须与账号一致；个人账号显示个人姓名，组织显示公司英文名。B 端建议组织。
- **公证会不会被拒**：常见原因：嵌套可执行/dylib 未签、未开 hardened runtime、`.app` 里有未签的 bundle、时间戳失败；CI 日志会拉 `notarytool log`，逐项修即可。PyInstaller 常见修法是先显式签 `Contents/MacOS/*` 与嵌套框架，再签整包。
- **公证成功但仍有警告**：确认 DMG 已 `stapler staple`，且用户下载的是新 DMG（新 manifest/新文件名/新 SHA-256）；老 DMG 仍需要旧指引。
- **证书/账号过期**：会员/证书过期后新版本不能签名；旧版本已装用户不受影响；提前续费并重签。
- **是否影响 Windows？** 不影响；Windows 1.5.7 继续使用，两边版本可按上述 1.5.8 统一。
- **能不能不买账号？** 可以继续 ad-hoc + 页面/客服指引（已上线）；但每个 Mac 客户首次都会被拦，受管 Mac 还可能无法放行，B 端体验差。

---

## 8. 参考（Apple 官方）

- [Apple：在 Mac 上安全地打开 App](https://support.apple.com/zh-cn/102445)
- [Apple：分发前对 macOS 软件进行公证](https://developer.apple.com/cn/documentation/Security/notarizing-macos-software-before-distribution)
- [Apple：Notarizing macOS software before distribution](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)
- [Apple Developer App：注册/续订（中国大陆 ¥688/年）](https://developer-rno.apple.com/cn/help/account/membership/enrolling-in-the-app)
- [Apple Developer Program 注册](https://developer.apple.com/programs/enroll/)
- [App Store Connect API Keys](https://appstoreconnect.apple.com/access/integrations/api)

---

## 9. 现在的待办（你）

1. 决定主体：**个人**（快）或 **组织**（需 D-U-N-S，显示公司名）。
2. 注册 Apple Developer Program（¥688/年）。
3. 按 §2、§3 生成 `.p12` 与 `.p8`，按 §4 填好 7 个 GitHub Secrets。
4. 告诉我“账号/Secrets 已就绪”，我改 CI、出包、公证、验收并上线。

---

## 10. CI 准备状态（2026-12-14 已测试）

- `.github/workflows/build-macos.yml` 已改好（矩阵双架构）：
  - 有 `MACOS_CERT_P12_BASE64` → Developer ID 签名 + `notarytool` 公证 + `stapler` + `spctl` 验证；
  - 无 → 自动回退 ad-hoc（测试包不阻塞）；
  - DMG staging 增加 `Applications` 快捷方式 + `首次打开说明.txt`。
- **ad-hoc 路径已实测通过**：GitHub Actions run `49269524536`（分支 `mac-notarize-prep`）——
  `macOS (arm64)` / `macOS (x64)` 均 success；签名步骤走 ad-hoc；新 DMG 打包成功；挂载→启动→health 冒烟通过。
- 尚未执行的部分：Developer ID 签名 + 公证（等 §4 的 7 个 Secrets 配好即可跑）。
- 拿到 Secrets 后的下一步：
  1. 我推送当前分支并触发 workflow → 看 `notarytool` 结果；若 Rejected 自动拉日志修嵌套签名；
  2. 验证 `stapler validate`、`spctl accepted`、`codesign Authority=Developer ID`；
  3. 决定版本号（建议 1.5.8，Windows+macOS 统一或 mac-only），上传 OpenList、更新 manifest/下载页、`deploy/check_download_page.py` 校验；
  4. 用一台干净 Mac 从浏览器下载新 DMG 验证“双击即开”。


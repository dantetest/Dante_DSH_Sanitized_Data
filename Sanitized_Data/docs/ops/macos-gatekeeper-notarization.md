# macOS「未打开 Sanitized_Data / Apple 无法验证」原因与处理方案

- 日期：2026-12-14
- 触发：客户下载 macOS 版后双击，出现「未打开 “Sanitized_Data” — Apple 无法验证 “Sanitized_Data” 是否包含可能危害 Mac 安全或泄漏隐私的恶意软件。」（截图：桌面 `微信图片_20261214183526_173_29.png`）
- 结论：**不是安装包损坏、不是功能缺失，是 macOS Gatekeeper 对“未 Apple 公证”应用的默认拦截**。放行一次即可正常使用；根本解决需要 Apple Developer 签名 + 公证。

## 1. 根因（已核对）

- 当前 macOS 包（最新 1.5.6 DMG）由 GitHub Actions 构建，签名步骤为：
  `codesign --force --deep --sign - "dist/Sanitized_Data.app"` —— 即 **ad-hoc 签名**，不是 Apple Developer ID，且**未做 notarization（公证）**。
- 实际 1.5.6 DMG 内已确认有 `Sanitized_Data.app/Contents/_CodeSignature/CodeResources`（ad-hoc 签名有效，arm64 可运行），
  但没有 Developer ID / 公证票据（`stapler`）。
- 浏览器/微信下载的文件会带 `com.apple.quarantine` 隔离属性；未公证的 ad-hoc 应用首次打开就会被 Gatekeeper 拦下：
  - 截图中的「未打开 / Apple 无法验证」= 未公证 / 无法验证开发者（macOS 15 Sequoia 文案；只给「完成」按钮）；
  - macOS 15 起右键「打开」不再直接绕过，需要「系统设置 → 隐私与安全性 → 仍要打开」或终端移除隔离属性。
- 1.5.6 之前一直是「免签名测试包」定位（见 `docs/qa/macos-v1.2.x-status.md`），没有 Apple 开发者账号；所以**每个 Mac 客户都会遇到**，不是个例。
- 下载页此前也没有 macOS 首次打开指引（已在本轮补上）。

## 2. 立即处理（给客户，1 分钟）

把下面这段发给客户（按截图是 macOS 15 风格，步骤已兼容 13/14）：

> 您好，这个提示不是安装包损坏，是 macOS 对“尚未经过 Apple 公证”的第三方软件的默认拦截，放行一次即可。
>
> 1. 先把 `Sanitized_Data.app` 拖进「应用程序」文件夹。
> 2. 双击 App，弹窗点「完成」；打开「系统设置」→「隐私与安全性」，往下滚到「安全性」，找到 Sanitized_Data 被阻止的提示，点 **「仍要打开」** → 输入开机密码 / Touch ID → 再点「打开」。
> 3. 如果找不到「仍要打开」：打开「终端」（启动台搜索 Terminal），粘贴执行：
>    `xattr -dr com.apple.quarantine /Applications/Sanitized_Data.app`
>    然后重新打开 App。（macOS 13/14 也可以右键 App →「打开」→「仍要打开」。）
> 4. 请确认芯片：Apple 芯片（M1/M2/M3/M4）下载 `arm64`；Intel 下载 `x64`（终端 `uname -m` 可看：arm64 / x86_64）。
>
> 首次放行后系统会记住，之后直接双击即可。我们正在推进 Apple 正式签名与公证，后续版本不再需要这一步。

高级备选（不想点系统设置时；`curl` 下载不经过浏览器隔离，再清一次隔离属性）：

```bash
# Apple 芯片用 arm64；Intel 把文件名换成 x64
curl -L -o /tmp/Sanitized_Data.dmg https://sd.blctek.com/updates/Sanitized_Data-1.5.6-arm64.dmg
hdiutil attach /tmp/Sanitized_Data.dmg
cp -R "/Volumes/Sanitized_Data/Sanitized_Data.app" /Applications/
hdiutil detach "/Volumes/Sanitized_Data"
xattr -dr com.apple.quarantine /Applications/Sanitized_Data.app
open /Applications/Sanitized_Data.app
```

注意 / 不要做：

- **不要**让客户执行 `sudo spctl --master-disable`（全局关闭 Gatekeeper，不安全，也不解决内部签名问题）。
- 若客户是公司 MDM/受管 Mac，「仍要打开」可能被策略隐藏：需要 IT 放行或改用已公证版本。
- 若提示变成「已损坏，无法打开」：先重新下载并核对 DMG SHA-256，再执行 `xattr -dr com.apple.quarantine /Applications/Sanitized_Data.app`；仍不行看是否下错架构（arm64/x64）。

## 3. 本轮已做的站点/文档改进（免费、立即生效）

- `/download`：macOS 卡片下方新增常显说明「首次打开提示『未打开 / Apple 无法验证』怎么办」——
  macOS 15 系统设置路径、macOS 13/14 右键路径、`xattr` 终端命令、芯片选择、公证说明。
- `/faq`：新增 **Q11**「macOS 提示『未打开 Sanitized_Data / Apple 无法验证』怎么办？」并同步 FAQ JSON-LD。
- `docs/install-guide.md`：新增 §2.5「安装（macOS DMG）」+ 排障表 3 行（Apple 无法验证 / 已损坏 / 架构不对）。
- `README.md`：顶部与 macOS 说明指向本文档。
- 这些改动不改变安装包与 manifest；只补用户指引。

## 4. 方案对比

| 方案 | 成本/周期 | 用户体验 | 建议 |
|---|---|---|---|
| A. 仅邮件/页面指引（现状 + 本轮补充） | 0 元 / 立即 | 首次需按步骤放行或终端命令；B 端/医院/律所受管 Mac 可能过不了 IT | 立即止血，适合个人/技术用户 |
| B. 保持 ad-hoc + DMG 内附说明/Applications 快捷方式 + curl 一键安装 | 0 元 / 0.5–1 天（重建 DMG） | 仍需放行或终端；但降低“找不到按钮”的客诉 | 可在下一次 macOS 构建时做 |
| **C. Apple Developer Program + Developer ID 签名 + 公证** | **¥688/年** + 1–3 天（个人）或 1–2 周（组织，需 D-U-N-S） | **双击即开、无警告**；系统显示已验证开发者 | **推荐做**，尤其面向律所/医院/企业 |
| D. Mac App Store | 需审核/上架改造 | 无警告，但上架周期与合规要求高 | 暂不推荐 |

> Apple Developer Program 中国大陆价格：¥688/年（Apple Developer App / 官方帮助页面）。
> 公证本身不额外收费；每个 macOS 版本发布需重新签名+公证（证书可复用，CI 自动化）。
> 参考：[Apple 官方：在 Mac 上安全地打开 App](https://support.apple.com/zh-cn/102445)、
> [Apple 官方：分发前对 macOS 软件进行公证](https://developer.apple.com/cn/documentation/Security/notarizing-macos-software-before-distribution)、
> [Apple Developer App 注册/续订帮助（¥688/年）](https://developer-rno.apple.com/cn/help/account/membership/enrolling-in-the-app)。

## 5. 如果走方案 C：落地清单

> 一步一步的账号注册、证书/API Key 生成、GitHub Secrets 名称与填法：
> 见 [macOS Apple 签名 + 公证 · 办理与落地方案](macos-signing-setup.md)。
> CI 已预留条件签名/公证流程（未配置 Secrets 时自动回退 ad-hoc，不阻塞测试构建）。

1. **账号**：注册 Apple Developer Program（个人或组织）。
   - 个人：Apple ID + 实名，约 1–3 天；签名显示个人姓名。
   - 组织：需 D-U-N-S 编号/公司资质，可能 1–2 周；签名显示公司名，更适合 B 端。
   - 中国大陆可用 Apple Developer App 注册/续订（¥688/年）。
2. **证书**：创建 `Developer ID Application` 证书；导出 `.p12`（设置强密码）。
3. **公证凭据**：App Store Connect 创建 API Key（`AuthKey_XXXX.p8`，记录 Key ID、Issuer ID）。
4. **GitHub Actions secrets**（只放仓库 Secrets，不入库）：
   `MACOS_CERT_P12_BASE64`、`MACOS_CERT_PASSWORD`、`MACOS_KEYCHAIN_PASSWORD`、
   `ASC_KEY_ID`、`ASC_ISSUER_ID`、`ASC_KEY_P8_BASE64`。
5. **Workflow 改造**（`.github/workflows/build-macos.yml`）：
   - 导入证书到临时 keychain；
   - 对 App 及嵌套可执行文件签名：
     ```bash
     codesign --force --deep --options runtime --timestamp \
       --sign "Developer ID Application: <组织/姓名> (TEAMID)" "dist/Sanitized_Data.app"
     codesign --verify --deep --strict --verbose=2 "dist/Sanitized_Data.app"
     ```
     > 若 notarization 报嵌套代码未签名，改用显式签 `Contents/MacOS/Sanitized_Data`、`Sanitized_Data_MCP`、`Python.framework` 与 `_internal` 下 dylib（`--deep` 对 PyInstaller 包不一定一次通过，需按 notary log 修）。
   - 制作 DMG（建议加 `/Applications` 快捷方式 + `首次打开说明.txt`）；
   - 公证并装订：
     ```bash
     xcrun notarytool submit "Sanitized_Data-${APP_VERSION}-arm64.dmg" \
       --key p8 --key-id "$ASC_KEY_ID" --issuer "$ASC_ISSUER_ID" --wait
     xcrun stapler staple "Sanitized_Data-${APP_VERSION}-arm64.dmg"
     spctl -a -vv -t open --context context:primary-signature "Sanitized_Data-${APP_VERSION}-arm64.dmg"
     ```
   - 对 app 也可公证后 staple；`spctl -a -vv /Applications/Sanitized_Data.app` 应显示 `accepted` / `Notarized Developer ID`。
6. **发布**：重新构建并发布 macOS DMG；更新 `latest.json` 与下载页；保留旧版说明。
7. **回归**：在一台干净 Mac 上**通过浏览器下载** DMG → 挂载 → 拖入 Applications → 双击，确认无警告；`xattr -l` 无 quarantine；`stapler validate` 通过。

## 6. 下一次 macOS 构建顺带建议（即使暂不公证）

- DMG 制作时加入：
  - `Applications` 符号链接（方便拖入）；
  - `首次打开说明.txt`（两步图/命令）；
  - 可选 `Install.command`：复制 app 到 `/Applications` 并执行 `xattr -dr com.apple.quarantine`（仍需用户首次允许脚本）。
- DMG 文件命名/下载页按架构提示（arm64 / x64），并在下载页保留本轮 macOS 首次打开说明。
- 版本策略：macOS 若只修打包/签名，可发 1.5.8（仅 mac）或随下个版本一起；避免与 Windows 版号混淆时在 manifest / 页面注明。

## 7. 当前状态

- 生产 macOS 最新：**1.5.6**（arm64 / x64 DMG，ad-hoc 签名、未公证）。
- 立即可用：按 §2 步骤放行；或使用 §2 的 curl 命令。
- 站点指引已补充（`/download`、`/faq`、`docs/install-guide.md`、`README`）。
- CI 已预留 Developer ID 签名/公证流程并跑通 ad-hoc 回退路径（GitHub Actions run 49269524536；新 DMG 含 Applications 快捷方式 + 首次打开说明）；
  办理步骤与 Secrets 清单见 [macos-signing-setup.md](macos-signing-setup.md)。
- 待决策：是否申请 Apple Developer Program（¥688/年）并做 Developer ID 签名 + 公证；确定后可按 §5 接入 CI，并在下一版 macOS 构建中交付“双击即开”的 DMG。

# AnchorHop v1.4.2

> **一键配静态 IP，查网络通畅，按应用切节点，现已新增「网络急救中心（Network Doctor）」。** 面向 [FlClash](https://github.com/concord-net/FlClash) 的非官方独立 Windows 桌面伴侣工具。

## 下载与完整性校验

请仅从本仓库官方 Releases 下载以下文件：

- `AnchorHop-v1.4.2-windows-x64-portable.zip`（Windows 10 / 11 x64 便携版，免装 Python / WebView2）
- `SHA256SUMS.txt`

在 PowerShell 中核验 SHA-256：

```powershell
Get-FileHash .\AnchorHop-v1.4.2-windows-x64-portable.zip -Algorithm SHA256
```

比对值应与 `SHA256SUMS.txt` 中 `v1.4.2` 条目完全一致：

```text
24a0e01c05727bc748c657d558957c2bd1b9f1326b1ad546143b7500245d9242
```

---

## v1.4.2 核心新增：网络急救中心（Network Doctor）

专为解决“浏览器能上网、但桌面 AI/应用在纯 TUN 或本地代理下连不上”的 4 类高频真实故障打造，坚持 **100% 只读全面诊断 → 差异预览确认 → Windows DPAPI 加密备份 → 一键回滚**：

1. **纯 TUN 路由专项诊断与源头修复**：
   - 使用 Win32 IP Helper API（`GetIpForwardTable2 / GetBestRoute2 / GetIfEntry2`）做完整 CIDR 区间覆盖分析，动态识别运行时 Fake-IP 池（`28.0.0.0/8` / `198.18.0.0/16`）、假 IP 最佳路由、`SYN_SENT` 卡死连接与轻量 `204` 三路探活；
   - 当检测到假 IP 池存在路由缺口且 FlClash 开启了 `bypassPrivateRoute`（78 条分裂路由丢段诱因）时，提供**源头一键关闭绕过私有路由**修复（内网直连仍由规则顶部 `GEOSITE/GEOIP private` 兜底）；同时支持可选 UAC 单样本 `/32` 临时路由租约。
2. **Codex 应用代理端口失配修复**：
   - 自动交叉探测本机真实代理端口（绝不写死 `7890`），扫描 `~/.codex/.env`（兼容 `CODEX_HOME` 与大小写变体），逐字节保留协议/认证/注释/BOM/换行仅替换失效端口，修后执行 TCP + SOCKS5 + HTTPS 三层探活。
3. **Gemini 原生代理解析兼容修复（实验性）**：
   - 严格校验 `%APPDATA%\gemini\flags` 真实目录与双层 JSON 结构（不符即停不乱改），同步处理开关 `45927467`，提供可选只读防覆盖、日志验真与完整属性回滚。
4. **Microsoft Store 与双开系统代理兼容修复**：
   - 纯 TUN 下安全关闭 FlClash 托管的双开系统代理（绝不诱导退回系统代理），可选仅为 `Microsoft.WindowsStore_8wekyb3d8bbwe` 补充单条 UWP 回环豁免与确认重启后台商店；共存服务（如 `clash-verge-service`）只报告不擅自停用。
5. **脱敏报告可读性升级与容错加固**：
   - 导出脱敏急救报告保留 `28.0.0.x`、`198.18.x.x`、`127.0.0.1` 等标准假 IP / 回环网段（真实公网 IP、局域网 IP、用户名、URL 与凭据继续严格打码），并在遇到异常时于「查看证据」给出脱敏定位阶段。

---

## 兼容性与安全提示

- **系统环境**：Windows 10 / Windows 11（`x64`），已通过 90 项自动化测试与 `100% / 125%` 缩放验收。
- **未签名提示**：开源发行包尚未购买商业代码签名证书，Windows SmartScreen 提示未知发布者属正常现象；请仅从本页下载并核对 `SHA256SUMS.txt`，切勿关闭杀毒软件。

完整更新记录见 [CHANGELOG.md](../CHANGELOG.md)。

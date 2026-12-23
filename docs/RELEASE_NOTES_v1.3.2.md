# AnchorHop v1.3.2

> **一键配静态 IP，查网络通畅，按应用切节点。** 面向 [FlClash](https://github.com/concord-net/FlClash) 的非官方独立 Windows 桌面伴侣工具。

## 下载与完整性校验

请仅从本仓库官方 Releases 下载以下文件：

- `AnchorHop-v1.3.2-windows-x64-portable.zip`（Windows 10 / 11 x64 便携版，免装 Python / WebView2）
- `SHA256SUMS.txt`

在 PowerShell 中核验 SHA-256：

```powershell
Get-FileHash .\AnchorHop-v1.3.2-windows-x64-portable.zip -Algorithm SHA256
```

校验值应与 `SHA256SUMS.txt` 中 `v1.3.2` 条目一致：

```text
8250e25e1ffcb4e506fdf9684e7ee78f2d4471a026ff8a213b4cb1558a5c6ec5
```

---

## 核心能力（首次公开发布）

1. **一键配置静态 IP 节点（专为 Google / Claude / AI 场景优化）**：支持优先离线读取本机 FlClash 已有订阅并保留流量/到期快照，填入静态 IP 即可一键生成极简双选项卡配置（`出口开关` + `订阅节点`），并支持开启 7 大 GEOSITE 场景将 AI 平台与 Google 账号锁定到固定静态出口。
2. **六段测试网络环境通畅度**：纵向逐段核查本机网络、内核握手、代理环境（自动识别规则/全局模式、端口占用及 Tailscale / WireGuard 等冲突虚拟网卡）、第一跳中转、固定出口 IPv4 与目标网站，异常时支持一键复制脱敏诊断文本。
3. **拖拽更改任意软件或网站节点**：直接将 `.exe` 或桌面 `.lnk` 快捷方式拖入窗口（或手动添加域名、从运行进程选择），单独指定走「链式静态 / 独立静态 / 普通订阅 / 直连」，写入前自动备份、异常自动回滚。
4. **附带实用能力**：首页按应用聚合实时连接与速率、顶栏一键隐私打码、以及可信局域网扫码导入手机（自动剥离 Windows `.exe` 规则，90 秒定时关闭，内置同网段防火墙放行引导）。

### v1.3.2 修复项

- 修复中文 Windows 11 环境下 `netsh` 输出单字「方向: 入」与控制台编码混用导致的防火墙状态误判。
- 优化局域网扫码弹窗提示与状态刷新体验。

---

## 首次使用

1. 安装受支持的 [FlClash Windows x64](https://github.com/concord-net/FlClash/releases) 客户端（已实测 `0.9.7`）。
2. 将便携 ZIP 解压到固定目录，双击运行 `AnchorHop.exe`（可先运行 `AnchorHop.exe --demo` 无风险预览演示界面）。
3. 进入「配置中心」，读取本机已有订阅并填入自有静态 IP 代理，一键生成并导入 FlClash 即可开始使用。

---

## 兼容性、安全与回退

- **系统环境**：Windows 10 / Windows 11 64 位（`x64`），已通过 `100%` / `125%` 缩放与 `1366×768` 窗口布局回归测试。
- **未签名提示**：当前开源发行包尚未购买商业代码签名证书，Windows SmartScreen 可能弹出未知发布者提示。请核对 `SHA256SUMS.txt` 或从源码自行构建，切勿关闭杀毒软件。
- **隐私与局域网边界**：全部配置与分流均在本机处理、零遥测、不内置任何代理节点。手机扫码使用局域网 HTTP（默认 90 秒、支持有限次数客户端重试），请仅在可信局域网内使用并在完成后关闭分享。
- **卸载与清理**：在「设置与备份 → 桌面集成」移除桌面快捷方式、必要时在 Windows 防火墙高级设置中删除 `AnchorHop LAN QR Import` 规则，最后删除解压目录即可。

完整更新记录见 [CHANGELOG.md](../CHANGELOG.md)。

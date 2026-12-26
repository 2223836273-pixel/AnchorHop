<div align="center">

  <img src="assets/branding/anchorhop-128.png" alt="AnchorHop Logo" width="108" height="108" />

  <h1>AnchorHop</h1>

  <p><strong>一键配静态 IP，查网络通畅，按应用切节点。</strong></p>
  <p>面向 <a href="https://github.com/concord-net/FlClash">FlClash</a> 的 Windows 桌面伴侣工具。<br />专为使用 <strong>Google、Claude、ChatGPT 等 AI 工具</strong> 需要配置固定静态 IP、排查网络通畅度以及按软件/网站换节点的场景打造。</p>

  <p>
    <strong>简体中文</strong> · <a href="./README.en.md">English</a>
  </p>

  <p>
    <a href="https://github.com/2223836273-pixel/AnchorHop/releases/latest">
      <img src="https://img.shields.io/github/v/release/2223836273-pixel/AnchorHop?style=flat-square&color=0d9488" alt="Latest Release" />
    </a>
    <img src="https://img.shields.io/badge/platform-Windows%20x64-1e3a5f?style=flat-square" alt="Windows x64" />
    <a href="./LICENSE">
      <img src="https://img.shields.io/badge/license-MIT-38bdf8?style=flat-square" alt="License" />
    </a>
    <a href="https://github.com/2223836273-pixel/AnchorHop/actions/workflows/ci.yml">
      <img src="https://img.shields.io/github/actions/workflow/status/2223836273-pixel/AnchorHop/ci.yml?style=flat-square" alt="CI Status" />
    </a>
  </p>

  <p>
    <a href="https://github.com/2223836273-pixel/AnchorHop/releases/latest"><strong>下载 Windows 版</strong></a>
    ·
    <a href="#它主要解决哪-3-个问题">核心卖点</a>
    ·
    <a href="#30-秒快速开始">快速开始</a>
    ·
    <a href="#常见问题-faq">常见问题</a>
    ·
    <a href="#隐私与安全边界">隐私与安全</a>
  </p>

</div>

<br />

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/images/showcase-hero-light.png" />
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/showcase-hero-dark.png" />
    <img src="docs/images/showcase-hero-dark.png" alt="AnchorHop 首页总览与双跳链路" width="100%" />
  </picture>
  <sub>全部截图均在 <code>--demo</code> 演示模式下基于纯虚构数据采集，支持深色 / 浅色双主题自动跟随系统</sub>
</div>

---

## 它主要解决哪 3 个问题？

平时用 FlClash 上网、用 **Google、Claude、ChatGPT** 或其他风控严格的 AI / 海外服务时，最头疼的无非是三件事——AnchorHop 把它们全部做成了点几下就能搞定的图形化操作：

| 核心痛点 | 以前的做法 | 用 AnchorHop 之后 |
| :--- | :--- | :--- |
| **1. 用 Google / Claude / AI 需要静态 IP，配置太麻烦** | 手改冗长的 YAML 链式代理（`dialer-proxy`），导进 FlClash 后冒出四五个绕晕人的代理组 | **表单一键配好静态 IP 链式配置**：直接离线读取本机 FlClash 已有订阅，填入静态 IP 自动组装；导入后默认只留 **`出口开关` + `订阅节点`** 2 个清爽选项卡，还能按 7 大场景默认把 AI 与 Google 账号锁在静态 IP 上 |
| **2. 网络连不上或卡顿，不知道哪里出问题** | 网页转圈超时只能瞎切节点、反复重启，看到代理软件“绿灯”照样打不开网页 | **六段网络通畅度体检**：从本机网络 → 内核握手 → 代理环境（自动识别 Tailscale / WireGuard 等冲突虚拟网卡）→ 中转节点 → 静态固定出口 → 目标网站，逐段亮出耗时与真原因 |
| **3. 想改某个网站或软件走的节点，改规则太折腾** | 查 `.exe` 进程名、翻规则集手写语法、一不小心改崩还得自己还原 | **拖进来就能改软件/网站节点**：把桌面快捷方式或 `.exe` 直接拖入窗口，或输入域名，单独指定它走「链式静态 / 独立静态 / 普通订阅 / 直连」，写入前自动备份、出错自动回滚 |

> **附带顺手好用的小能力**：电脑端配好后支持**可信局域网扫码导入手机**（自动剔除 Windows `.exe` 规则，不经微信/云端），顶栏还自带一键**隐私打码**，截屏或分享给朋友不怕露真实节点与 IP。

---

## 30 秒快速开始

> **独立声明**：AnchorHop 是面向 [FlClash](https://github.com/concord-net/FlClash) 的**非官方独立 Windows 桌面伴侣工具**，与 FlClash 原团队无官方隶属关系。软件**不内置**任何代理节点、订阅链接或第三方客户端安装包。

1. **安装受支持的 FlClash 客户端**：前往 [FlClash Releases](https://github.com/concord-net/FlClash/releases) 安装 Windows x64 版本（已实测 `0.9.7`）。
2. **下载并校验 AnchorHop**：前往本仓库 [Releases](https://github.com/2223836273-pixel/AnchorHop/releases/latest) 下载 `AnchorHop-v1.6.1-windows-x64-portable.zip`，并对照同页 `SHA256SUMS.txt` 校验 SHA-256。
3. **解压运行（免安装任何运行库）**：解压到固定目录，双击 `AnchorHop.exe` 即可打开：
   - 想先无风险看界面，可在终端运行 `AnchorHop.exe --demo`（纯虚构数据，不读写本机配置）；
   - 如需桌面快捷方式，可在「设置与备份 → 桌面集成」中一键创建、修复或移除。
4. **3 步配好你的静态 IP**：打开「配置中心」，直接读取本机 FlClash 已有订阅（保留原流量与到期快照）或填入自有 HTTPS 订阅 → 粘贴你的静态 IP 代理信息 → 点「一键生成并导入所选配置」，即可在「出口体检」和「应用分流」中随时测通畅、改节点。

---

## 功能实拍

### 01 · 一键配置静态 IP 节点（专为 Google / Claude / AI 场景优化）
不用懂 YAML 语法，也不用手动写 `dialer-proxy`：
- 支持优先**离线读取本机 FlClash 已有订阅**并透传流量/到期信息；
- 可自由勾选生成「原始订阅 / 独立静态出口 / 链式组合」独立配置，并在生成前用**可视化节点选择器**搜索首选中转节点；
- 默认**简单模式**只向 FlClash 暴露 `出口开关` 与 `订阅节点` 2 个清爽选项卡；切到**高级场景分流**后，可一键按 **7 大 GEOSITE 场景**把 AI 平台、Google 账号与服务锁定到固定静态出口，而把海外影音留在高速普通订阅。

![一键配置静态 IP 与 7 大场景分流](docs/images/showcase-setup.png)

<details>
<summary>展开查看：可视化首选中转节点选择器截图</summary>
<br />
<p align="center">
  <img src="docs/images/node-picker-dark.png" alt="可视化节点选择器" width="72%" />
</p>
</details>

---

### 02 · 六段测试网络环境通畅度
不再靠猜：点一下「开始六段体检」，纵向逐段核查 **01 本机网络 → 02 内核握手 → 03 代理环境（识别规则/全局模式、端口占用及 Tailscale / WireGuard 等冲突虚拟网卡）→ 04 第一跳中转 → 05 固定出口 IPv4（区分链路连通、预期一致与 TUN/DNS 超时提示）→ 06 目标网站**，异常时可直接一键换中转、切规则模式或复制脱敏诊断文本。

![六段网络环境通畅度体检](docs/images/showcase-diagnostics.png)

---

### 03 · 拖拽更改任意软件或网站所使用的节点
想让某个桌面软件强制走固定静态 IP、某个播放器走普通订阅、或者某个国内网站直接直连？直接把 `.exe` 或桌面 `.lnk` 快捷方式拖进虚线框（或手动输入域名、从当前运行进程里选），下拉选好出站策略并保存即可。首页「总览」也会按软件聚合显示每个程序当前走的线路、连接数和实时速率。

![拖拽更改软件或网站节点](docs/images/showcase-routing.png)

<div align="center">
  <img src="docs/images/demo-routing.gif" alt="拖拽应用并切换出站策略演示动图" width="84%" />
  <br />
  <sub>操作演示：拖入示例应用 → 展开选择「链式静态」→ 保存分流规则（演示模式虚构数据）</sub>
</div>

---

### 04 · 电脑配好，可信局域网扫码导入手机
在电脑端配好静态 IP 组合配置后，不必把带账号密码的 YAML 发到聊天软件：点击「手机扫码」，自动剔除 Windows 专属 `.exe` 规则并在所选局域网网卡开放限时二维码，Android FlClash / iOS Clash Mi / Stash 同 Wi-Fi 一扫即导。

![局域网扫码导入手机](docs/images/showcase-mobile.png)

---

### 05 · 网络急救中心（Network Doctor · `v1.6` 升级 9 项 + 抖动抓现行监测）
专为“浏览器明明能上网、但桌面应用连不上，或隔一段时间节点集体超时又自愈”的真实 Windows 痛点打造，坚持 **100% 只读全面诊断 → 差异预览/勾选确认 → DPAPI 加密备份 → 一键回滚**：
- **01 纯 TUN 网络**：校验运行时假 IP 池（`28.0.0.0/8` / `198.18.0.0/16`）CIDR 覆盖完整性、假 IP 最佳路由、`SYN_SENT` 卡死连接、三路 204 探活、虚拟网卡“只发不收”死隧道及 24h 端口告警；命中绕过私网分裂路由丢段时支持源头一键关闭 `bypassPrivateRoute`。
- **02 失效 / 残留本机系统代理**：识别关闭后残留的 `ProxyServer` 或无人监听的本机死端口（自动跳过远端企业代理与 PAC），零 UAC 清理并刷新 WinINet `(39, 37)`，支持一键回滚。
- **03 Codex 应用代理 / 04 Gemini 原生代理解析 / 05 Microsoft Store 双开冲突**：自动探测本机真实代理端口修复 `~/.codex/.env`，兼容修复 Gemini 开关 `45927467`，纯 TUN 下安全关闭双开系统代理并检测共存服务（兼容 `clash_verge_service` 下划线名）。
- **06 冲突网络进程与服务清理**：只扫描代理 / VPN / 游戏加速器白名单家族（硬排除 Windows 核心、杀软、AnchorHop 与当前 FlClash 全家），默认全不勾选，先优雅关闭、超时弹窗二次确认后才强杀；并支持可逆停用冲突自启服务与开机计划任务（记录原启动类型、不卸载、可一键还原）。
- **07 代理稳定性与链路校准**：检测链式前置单节点锁定、节点存活/超时、TUN 出站丢包、`proxy-server-nameserver` 与 TUN MTU；支持实时切回自动容灾组（连续 2 次探活失败自动回退）、将自动容灾组一键升级为延迟优选 `url-test`、补齐国内代理域名 DNS 及对照校准 TUN `MTU=1500`（全部加密备份可回滚）。
- **08 Windows TCP 动态端口池 & 09 后台长连接与节能环境**：检测 `netsh` 动态端口池与近 7 天 `Event ID 4227 / 4266` 耗尽告警，支持经 UAC 扩充至 `50,000` 并记录原值一键回滚；核查接电自动睡眠、活跃物理网卡节能项（`*EEE` / `EnableGreenEthernet` / `PowerSavingMode`）与后台权限。
- **内置轻量只读「抖动抓现行监测器」**：默认关闭、底栏一键开关；常态每 60 秒只读采样（不触发全量节点测速），异常自动切 15 秒高频连拍 5 分钟，结合国内直连 / 7890 / TUN / 存活节点 / `TIME_WAIT` 与系统事件 `4227/4266/4199/1014` 自动归因，脱敏滚动写入 `doctor-backups/net-watch.jsonl`。

![网络急救中心](docs/images/showcase-doctor.png)

---

## 工作原理一览

AnchorHop **只负责本地生成配置、写入分流规则与检测通畅度，不中转你的任何网络流量**；所有实际连接都直接走你本机运行的 FlClash / Mihomo 内核：

```mermaid
flowchart LR
    A[Windows 软件 / 浏览器] --> B[FlClash 规则引擎]
    B -->|国内 / 指定直连| C[直连 DIRECT]
    B -->|影音 / 日常流量| D[订阅节点]
    B -->|Google / Claude / AI / 指定软件| E[链式静态]
    B -->|直连静态出口| F[独立静态]
    E --> G[第一跳订阅中转]
    G --> H[固定静态出口 IP]
    F --> H
    C --> I((目标网站 / 服务))
    D --> I
    H --> I
    J[AnchorHop 桌面助手] -. 本地配置 · 分流规则 · 通畅度体检 .-> B
```

---

## 常见问题 FAQ

<details>
<summary><strong>1. AnchorHop 可以脱离 FlClash 独立联网使用吗？</strong></summary>

不可以。AnchorHop 是面向 FlClash 的配置、体检与分流伴侣工具，需要搭配已安装的 FlClash 客户端及你自己的合法网络服务使用，软件本身不提供任何代理节点或转发服务。
</details>

<details>
<summary><strong>2. 我已经在 FlClash 里导入过订阅，还要重新找订阅链接吗？</strong></summary>

不需要。「配置中心」支持优先离线读取本机 FlClash 已有订阅配置，并保留原有的流量与到期快照，只需填好你的静态 IP 代理即可一键生成组合配置。
</details>

<details>
<summary><strong>3. 为什么可以生成三套配置？日常推荐选哪套？</strong></summary>

- **原始订阅**：保留原本全部节点，方便对照或回退；
- **独立静态出口**：直接连固定静态代理，不走中转；
- **链式组合（推荐）**：把固定静态出口挂在订阅中转之后，且只留 `出口开关` 与 `订阅节点` 两个选项卡，日常开这一套就够了。
</details>

<details>
<summary><strong>4. 为什么我在代理里切了普通节点，Google 或 Claude 还是走静态 IP？</strong></summary>

这是**规则模式（Rule）下场景分流按优先级生效**的预期行为：开启 7 大 GEOSITE 场景或应用分流后，命中「AI 平台」「Google 账号与服务」或你指定软件的流量会优先锁定到固定静态出口，其他普通网页才随 `出口开关` 切换。
</details>

<details>
<summary><strong>5. 为什么出口体检显示的公网 IP 和代理商给的接入 IP 不一样？</strong></summary>

部分静态代理商采用“入口 IP 与实际落地出口 IP 分离”的架构。第 05 步体检会分别判断「链路是否真正通公网」和「公网 IPv4 是否与预期一致」，让你一眼分清是线路断了还是出口地址不同。
</details>

<details>
<summary><strong>6. 同时开着 Tailscale / WireGuard 等虚拟网卡会导致断网或超时吗？</strong></summary>

可能会。Windows 上多个 TUN 虚拟网卡同时开启很容易触发路由表和 DNS 冲突，导致网页打不开或第 05 步长时间超时。第 03 步体检会自动扫描冲突虚拟网卡并给出提示，临时断开其他虚拟网卡或先切回系统代理即可排查。
</details>

<details>
<summary><strong>7. 改完「应用分流」并保存后，为什么已经打开的网页或软件没立刻换节点？</strong></summary>

两点原因：① 已建立的长连接不会中途改道，需要刷新网页或重启对应软件；② 在 FlClash `0.9.7` 中，修改内联规则集后通常需要在 FlClash 配置页重新点选/重载当前配置一次，内核才会加载最新规则。
</details>

<details>
<summary><strong>8. 手机扫码导入提示连接失败或超时怎么办？</strong></summary>

依次排查：① 手机与电脑必须在**同一个可信 Wi-Fi / 局域网**且未开启 AP 隔离；② 扫码前请先**临时关闭手机上的代理**；③ 在弹窗里选中真实物理网卡（非虚拟网卡），必要时点「一键放行防火墙」放行同网段入站；④ 二维码默认 90 秒过期，超时点「重新生成」。
</details>

<details>
<summary><strong>9. 首次双击运行 Windows SmartScreen 提示“未知发布者”安全吗？</strong></summary>

当前个人开源发行包尚未购买商业代码签名证书，Windows 首次运行新打包程序时弹出该提示属于正常现象。请只从本仓库官方 Releases 下载、对照 `SHA256SUMS.txt` 校验哈希或自行从源码构建，**切勿**关闭杀毒软件。
</details>

<details>
<summary><strong>10. 如何彻底卸载 AnchorHop 并清理系统改动？</strong></summary>

1. 如曾创建桌面快捷方式，先在「设置与备份 → 桌面集成」点击移除；
2. 如曾为手机扫码放行过防火墙，可在「Windows Defender 防火墙 → 高级设置 → 入站规则」删除 `AnchorHop LAN QR Import`；
3. 直接删除解压后的便携目录即可；需要恢复 FlClash 旧规则时可使用软件写入前留存的本地备份。
</details>

---

## 隐私与安全边界

- **纯本地处理，零遥测**：配置生成、分流规则与加密迁移包均在本机处理，不上传任何订阅链接、静态 IP 凭据、浏览记录或使用统计。
- **精确的联网范围**：程序仅在以下场景发起请求——① 轮询本机 FlClash 外部控制器（默认 `127.0.0.1`）获取实时连接与节点状态；② 用户主动点击拉取自有 HTTPS 订阅；③ 用户主动执行六段出口体检；④ 经用户明确确认后获取网站图标。
- **限时本机回环导入（电脑端）**：向本机 FlClash 导入配置仅监听 `127.0.0.1` 随机端口并使用一次性 Token，严格校验 `Host`、拒绝 `Origin`、禁止缓存，完成或超时后自动关闭。
- **可信局域网扫码导入（手机端）**：手机扫码会在所选局域网网卡上临时启动本机 HTTP 服务，默认开放 **90 秒**并支持有限次数的客户端重试（适配手机客户端探测），不经过云端。因配置含私人凭据，**请仅在可信局域网内使用并在导入完成后及时关闭分享**；可选创建的防火墙规则 `AnchorHop LAN QR Import` 仅限当前程序、TCP 与 `LocalSubnet`，随时可删。
- **配置变更与回滚**：修改规则集、本地控制器配置或执行「网络急救」任何文件写入前，均会留存备份（急救备份使用本机 Windows DPAPI 加密保存），写入异常自动回滚；涉及管理员权限的 UWP 回环豁免或临时路由操作均需用户显式二次确认与 UAC 授权，绝不静默提权。
- **安全反馈**：提交 Issue 前请先阅读 [SECURITY.md](./SECURITY.md)，严禁粘贴真实订阅链接、代理账号密码、私人 YAML 或控制器密钥。

---

## 支持环境与从源码构建

- **操作系统**：Windows 10 / Windows 11（64 位 `x64`），已通过 `100%` / `125%` DPI 缩放与 `1366×768` 最小窗口布局回归测试
- **配套客户端**：FlClash Windows x64（已验证 `0.9.7`）
- **便携版规格（`v1.4.2`）**：压缩包约 `37.5 MB`（解压后约 `90.5 MiB`，免装 Python / WebView2）

如需从源码运行或自行打包（需 Windows 10/11 x64 + Python 3.12 64 位）：

```powershell
git clone https://github.com/2223836273-pixel/AnchorHop.git
cd AnchorHop

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 运行完整自动化回归测试
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v

# 启动演示模式预览界面（纯虚构数据，不读写本机配置）
.\.venv\Scripts\python.exe -B app.py --demo
```

构建便携发行包（需在虚拟环境中安装 PyInstaller）：

```powershell
.\.venv\Scripts\python.exe packaging\build_release.py
```

---

## 开源许可与致谢

- AnchorHop 自研源代码采用 **[MIT License](./LICENSE)** 开源。
- 发行包运行时动态加载 **Qt 6 / PySide6 Essentials（LGPL-3.0）** 及其他开源组件，详细许可声明、源码地址与用户替换权见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
- 感谢 [FlClash](https://github.com/concord-net/FlClash) 社区提供的优秀开源客户端。

<div align="center">
  <sub>AnchorHop · by A-run</sub>
</div>

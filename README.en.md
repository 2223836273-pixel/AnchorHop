<div align="center">

  <img src="assets/branding/anchorhop-128.png" alt="AnchorHop Logo" width="108" height="108" />

  <h1>AnchorHop</h1>

  <p><strong>Static-IP chaining, 6-step diagnostics &amp; per-app routing for FlClash.</strong></p>
  <p>A Windows desktop companion for <a href="https://github.com/concord-net/FlClash">FlClash</a> built to solve three everyday headaches:<br />configuring <strong>static exit IPs for Google, Claude &amp; AI tools</strong>, testing network health, and changing which node specific apps or websites use.</p>

  <p>
    <a href="./README.md">简体中文</a> · <strong>English</strong>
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
    <a href="https://github.com/2223836273-pixel/AnchorHop/releases/latest"><strong>Download for Windows</strong></a>
    ·
    <a href="#3-problems-anchorhop-solves">Why AnchorHop</a>
    ·
    <a href="#quick-start">Quick Start</a>
    ·
    <a href="#faq">FAQ</a>
    ·
    <a href="#privacy--security">Privacy & Security</a>
  </p>

</div>

<br />

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/images/showcase-hero-light.png" />
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/showcase-hero-dark.png" />
    <img src="docs/images/showcase-hero-dark.png" alt="AnchorHop Overview" width="100%" />
  </picture>
  <sub>All screenshots are captured in <code>--demo</code> mode with synthetic data. Supports automatic dark &amp; light themes.</sub>
</div>

---

## 3 Problems AnchorHop Solves

If you rely on **Google, Claude, ChatGPT, or other risk-sensitive AI services** that benefit from a stable static exit IP while using FlClash on Windows, AnchorHop turns three tedious workflows into clear visual actions:

| Pain Point | Before | With AnchorHop |
| :--- | :--- | :--- |
| **1. Configuring a static IP for Google / Claude / AI is tedious** | Hand-editing YAML `dialer-proxy` chains and untangling 4–5 nested proxy groups in FlClash | **One-click visual static-IP chaining**: reads your existing local FlClash subscription offline, attaches your static IP, exports just **2 clean tabs** (`Exit Switch` + `Subscription Nodes`), and optionally locks AI & Google scenes onto your static exit |
| **2. Hard to tell why a connection stalls or fails** | Blindly toggling nodes when pages spin forever despite a "green" proxy indicator | **6-Step Network Health Check**: checks local NIC, core handshake, conflicting virtual NICs (Tailscale/WireGuard), relay latency, public static IPv4, and target site step by step |
| **3. Changing which node an app or website uses** | Looking up `.exe` process names and hand-editing rule files without safety nets | **Drag-and-drop app & domain routing**: drop `.exe` or Desktop `.lnk` shortcuts (or type a domain) to route individually via Chained Static, Standalone Static, Subscription, or Direct with automatic backups & rollback |

> **Plus handy extras**: **Trusted LAN QR Mobile Import** (strips Windows `.exe` rules automatically so Android/iOS clients import over local Wi-Fi without cloud relays) and a one-click **Privacy Mask** toggle before sharing screenshots.

---

## Quick Start

> **Disclaimer**: AnchorHop is an **unofficial, independent companion** for [FlClash](https://github.com/concord-net/FlClash) with no affiliation to the upstream project. It ships **no** proxy nodes, subscriptions, or third-party installers.

1. **Install FlClash**: Install a supported Windows x64 build of [FlClash](https://github.com/concord-net/FlClash/releases) (verified on `0.9.7`).
2. **Download & Verify**: Download `AnchorHop-v1.6.1-windows-x64-portable.zip` from [Releases](https://github.com/2223836273-pixel/AnchorHop/releases/latest) and verify its SHA-256 hash against `SHA256SUMS.txt`.
3. **Extract & Launch**: Unzip to a permanent folder and run `AnchorHop.exe`:
   - Run `AnchorHop.exe --demo` to explore the UI safely with synthetic data without touching local configs.
   - Manage your Desktop shortcut anytime under **Settings & Backup → Desktop Integration**.
4. **Set Up Your Static IP**: Open **Config Center**, load an existing local FlClash subscription offline (preserving quota metadata) or enter your own HTTPS subscription + static proxy credentials, then click generate & import into FlClash.

---

## Feature Tour

### 01 · Effortless Static-IP Chaining for Google / Claude / AI
No manual YAML editing or `dialer-proxy` debugging:
- Reads existing local FlClash subscriptions offline and preserves subscription quota/expiration info;
- Generates standalone Original / Standalone Static / Chained Combo profiles with a searchable visual relay node picker;
- Simple Mode exposes just **2 clean tabs** (`Exit Switch` + `Subscription Nodes`), while **Advanced Scene Routing** adds **7 GEOSITE scenes** so AI Platforms and Google Accounts stay anchored to your static IP while everyday streaming uses fast subscription nodes.

![Static-IP Setup and 7 GEOSITE Scenes](docs/images/showcase-setup.png)

<details>
<summary>View Visual Relay Node Picker screenshot</summary>
<br />
<p align="center">
  <img src="docs/images/node-picker-dark.png" alt="Visual Relay Node Picker" width="72%" />
</p>
</details>

---

### 02 · 6-Step Network Health & Connectivity Check
Verify every hop in order: **01 Local Network → 02 Core Handshake → 03 Proxy Environment (Rule/Global mode, port checks, and Tailscale/WireGuard virtual NIC conflict detection) → 04 Relay Hop → 05 Fixed Exit IPv4 (with TUN/DNS timeout hints) → 06 Target Website**, with one-click anonymized diagnostics copy.

![6-Step Network Health Check](docs/images/showcase-diagnostics.png)

---

### 03 · Drag-and-Drop Per-App & Per-Site Node Switching
Drop `.exe` binaries or `.lnk` shortcuts directly into the drop zone, pick from running processes, or add custom domains to route each one via Chained Static, Standalone Static, Subscription, or Direct. The Overview tab aggregates active apps so you always see which route each app is using in real time.

![Drag-and-Drop App Routing](docs/images/showcase-routing.png)

<div align="center">
  <img src="docs/images/demo-routing.gif" alt="Drag-and-drop app routing demonstration" width="84%" />
  <br />
  <sub>Drop an app → choose "Chained Static" → save routing rules (synthetic demo data)</sub>
</div>

---

### 04 · Trusted LAN QR Mobile Import
After setting up your static-IP chain on Windows, click **Mobile QR** to strip Windows `.exe` rules automatically and open a timed local-network QR code for Android FlClash or iOS Clash Mi / Stash over the same Wi-Fi—zero cloud upload, with built-in local-subnet firewall guidance.

![LAN QR Mobile Import](docs/images/showcase-mobile.png)

---

### 05 · Network Doctor (9-Module Suite + Read-Only Jitter Watcher in `v1.6`)
Built for classic Windows networking headaches—apps timing out while browsers work, or periodic mass node timeouts that self-heal—strictly **read-only diagnosis → diff preview / opt-in checklist → DPAPI-encrypted backups → one-click rollback**:
- **01 Pure TUN Route Diagnostics & Fix**: Uses Win32 IP Helper APIs to verify runtime Fake-IP pool CIDR coverage (`28.0.0.0/8` / `198.18.0.0/16`), best-route checks, `SYN_SENT` stalls, 3-way 204 probes, send-only dead-tunnel detection, and 24h port exhaustion alerts; offers a one-click source fix to disable FlClash `bypassPrivateRoute`.
- **02 Stale / Dead Local System Proxy Cleanup**: Detects disabled residual `ProxyServer` values or dead loopback ports (skipping remote/enterprise proxies & PAC), clears cleanly with zero UAC + WinINet `(39, 37)` refresh, and supports one-click rollback.
- **03 Codex Proxy Port / 04 Gemini Proxy Resolver / 05 Microsoft Store**: Auto-detects active proxy ports for `~/.codex/.env`, safely toggles Gemini flag `45927467`, disables dual system proxy under pure TUN, and detects coexisting services (including `clash_verge_service`).
- **06 Conflicting Network Processes & Services Cleanup**: Strictly scoped to known proxy/VPN/accelerator families (hard-whitelisting Windows core, AV, AnchorHop, and active FlClash), all unchecked by default, graceful close first with explicit confirmation before force kill, plus reversible disable/restore for conflicting services & scheduled tasks (never uninstalls).
- **07 Proxy Stability & Chain Calibration**: Checks single-node relay pinning, live node counts, TUN outbound drops, `proxy-server-nameserver`, and TUN MTU; supports live failover switching (auto-reverts if 2 consecutive probes fail), upgrading `fallback` groups to `url-test` (`lazy: true`), domestic proxy DNS setup, and optional TUN `MTU=1500` calibration (all backed up & reversible).
- **08 Windows TCP Dynamic Port Pool & 09 Background Keep-Alive Environment**: Audits `netsh` ephemeral ports & 7-day `Event ID 4227 / 4266` alerts with reversible UAC expansion to `50,000` ports; audits AC sleep, physical NIC power-saving (`*EEE` / `EnableGreenEthernet` / `PowerSavingMode`), and app background permissions.
- **Built-in Read-Only Jitter Watcher**: Opt-in toggle (off by default); samples every 60s normally and bursts to 15s for 5 minutes on anomaly (without triggering full speedtests), auto-classifying LAN vs port exhaustion vs TUN vs upstream timeout into rolling redacted `doctor-backups/net-watch.jsonl`.

![Network Doctor](docs/images/showcase-doctor.png)

---

## How It Works

AnchorHop acts strictly as a **local configuration, routing, and diagnostics controller**—none of your actual network traffic passes through AnchorHop itself:

```mermaid
flowchart LR
    A[Windows Apps / Browsers] --> B[FlClash Rule Engine]
    B -->|Direct / Domestic| C[DIRECT]
    B -->|Streaming / Everyday| D[Subscription Nodes]
    B -->|Google / Claude / AI / Selected Apps| E[Chained Static]
    B -->|Direct Static| F[Standalone Static]
    E --> G[First-Hop Relay]
    G --> H[Fixed Static Exit IP]
    F --> H
    C --> I((Destination))
    D --> I
    H --> I
    J[AnchorHop Companion] -. Local Config · Rules · Diagnostics .-> B
```

---

## FAQ

<details>
<summary><strong>1. Can AnchorHop work without FlClash?</strong></summary>

No. AnchorHop is a desktop companion for FlClash. You need FlClash installed along with your own legitimate proxy/network services.
</details>

<details>
<summary><strong>2. Do I need to re-enter a subscription already imported into FlClash?</strong></summary>

No. Config Center reads existing local FlClash subscriptions offline and preserves subscription quota/expiration metadata where available.
</details>

<details>
<summary><strong>3. Why can I generate up to three separate profiles?</strong></summary>

- **Original Subscription**: Preserves your base subscription nodes for comparison or fallback.
- **Standalone Static Exit**: Connects directly to your static proxy without a relay hop.
- **Chained Combo (Recommended)**: Chains your static exit behind a relay node and exposes clean `Exit Switch` + `Subscription Nodes` tabs in one unified profile.
</details>

<details>
<summary><strong>4. Why did Google or Claude traffic stay on my static exit after switching the main node?</strong></summary>

In **Rule** mode, explicit app rules and enabled GEOSITE scenes (such as AI Platforms and Google Account & Services) take precedence over the default exit switch, keeping sensitive accounts anchored to your fixed static IP while everyday traffic uses your selected subscription node.
</details>

<details>
<summary><strong>5. Why does the detected public IPv4 differ from my static proxy's entry IP?</strong></summary>

Some static proxy providers separate ingress and egress IP addresses. Step 05 distinguishes between "exit is reachable" and "detected public IPv4 matches your expected IP" so you get an honest diagnosis.
</details>

<details>
<summary><strong>6. Can Tailscale or WireGuard conflict with FlClash TUN mode?</strong></summary>

Yes. Running multiple active TUN adapters simultaneously on Windows often causes routing or DNS stalls. Step 03 automatically checks for conflicting active virtual adapters and guides you to isolate them or switch temporarily to System Proxy.
</details>

<details>
<summary><strong>7. Why didn't an existing app switch routes immediately after saving rules?</strong></summary>

Existing long-lived sockets keep their original route until refreshed or restarted. In addition, FlClash `0.9.7` requires re-selecting or reloading the active profile once after editing inline rule-providers so the core loads the updated ruleset.
</details>

<details>
<summary><strong>8. Mobile QR import fails or times out—what should I check?</strong></summary>

Confirm that: (1) phone and PC are on the **same trusted Wi-Fi/LAN** without AP isolation; (2) mobile proxy is **temporarily turned off** while scanning; (3) the selected adapter is your physical LAN/Wi-Fi NIC and the local-subnet firewall rule is allowed; (4) the 90-second timer has not expired.
</details>

<details>
<summary><strong>9. Why does Windows SmartScreen show an "Unknown Publisher" warning?</strong></summary>

Current open-source releases are not commercially code-signed yet. Always download exclusively from official GitHub Releases, verify `SHA256SUMS.txt`, or build from source—never disable your antivirus software.
</details>

<details>
<summary><strong>10. How do I uninstall AnchorHop cleanly?</strong></summary>

1. Remove any Desktop shortcut via **Settings & Backup → Desktop Integration**.
2. If you allowed LAN QR firewall access, remove the inbound rule `AnchorHop LAN QR Import` in Windows Defender Firewall with Advanced Security.
3. Delete the extracted portable directory. Local FlClash backups created before edits remain available for rollback.
</details>

---

## Privacy & Security

- **Local-first, zero telemetry**: Profiles, routing rules, and encrypted migration archives are processed locally. No analytics, tracking, or credential uploads.
- **Explicit network boundaries**: Requests happen only for: (1) polling your local FlClash external controller (default `127.0.0.1`) for live connection state; (2) fetching your own HTTPS subscription when triggered; (3) running 6-step diagnostics; and (4) fetching website favicons only after explicit user confirmation.
- **Ephemeral loopback import (Desktop)**: Local handoff to FlClash binds strictly to `127.0.0.1` on an ephemeral port with a one-time token, strict `Host` validation, `Origin` rejection, and `no-store` cache headers.
- **Trusted LAN QR import (Mobile)**: Starts a temporary local-network HTTP server on the selected LAN interface for **90 seconds** with bounded client retries without cloud relays. Because profiles may contain private credentials, **use only on a trusted LAN and stop sharing once imported**. The optional `AnchorHop LAN QR Import` firewall rule is scoped to the current binary, TCP, and `LocalSubnet` only.
- **Safe backups & rollback**: Local FlClash preferences, rule sets, and Network Doctor edits are backed up before modification (Doctor backups are protected via Windows DPAPI) with automatic rollback on errors. Any elevated UAC action (Store UWP exemption or temporary route lease) requires explicit per-action confirmation—never silent elevation.
- **Responsible reporting**: Review [SECURITY.md](./SECURITY.md) before opening an issue. Never post real subscription URLs, proxy credentials, private YAML files, or controller secrets.

---

## Compatibility & Build from Source

- **OS**: Windows 10 / Windows 11 (`x64`), verified at `100%` / `125%` scaling and `1366×768` minimum window layout.
- **Companion Target**: FlClash Windows x64 (tested on `0.9.7`).
- **Portable Release (`v1.4.2`)**: ~`37.5 MB` ZIP (~`90.5 MiB` extracted; self-contained, no Python or WebView2 required).

Requires Windows 10/11 (`x64`) and Python 3.12 (64-bit):

```powershell
git clone https://github.com/2223836273-pixel/AnchorHop.git
cd AnchorHop

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Run the full automated regression suite
$env:PYTHONUTF8 = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v

# Launch UI safely in demo mode
.\.venv\Scripts\python.exe -B app.py --demo
```

Build the portable release archive (requires PyInstaller in the active venv):

```powershell
.\.venv\Scripts\python.exe packaging\build_release.py
```

---

## License & Notices

- AnchorHop original source code is licensed under the **[MIT License](./LICENSE)**.
- Packaged Windows binaries dynamically load **Qt 6 / PySide6 Essentials (LGPL-3.0)** and other open-source components. See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) for full license terms and upstream source links.

<div align="center">
  <sub>AnchorHop · by A-run</sub>
</div>

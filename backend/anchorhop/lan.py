"""One-time LAN HTTP handoff for importing generated YAML profiles on mobile devices."""

import ctypes
import http.server
import ipaddress
import os
import re
import secrets
import socket
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse as parse
from ctypes import wintypes
from pathlib import Path

import psutil
import yaml

from .core import sanitize_profile_name
from .rules import Problem

FW_RULE_NAME = "AnchorHop LAN QR Import"

_VIRTUAL_IF_TOKENS = (
    "flclash",
    "tailscale",
    "wireguard",
    "zerotier",
    "wintun",
    "loopback",
    "vethernet",
    "wsl",
    "docker",
    "vmware",
    "virtualbox",
    "hyper-v",
    "tun",
    "tap",
    "clash",
    "mihomo",
    "bluetooth",
    "蓝牙",
)
_CGNAT = ipaddress.IPv4Network("100.64.0.0/10")
_BENCH = ipaddress.IPv4Network("198.18.0.0/15")


def lan_candidates():
    """Return active private LAN IPv4 addresses [(iface_name, ip_str), ...], primary first."""
    stats = psutil.net_if_stats()
    addrs = psutil.net_if_addrs()
    primary_ip = ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            primary_ip = s.getsockname()[0]
    except OSError:
        primary_ip = ""

    items = []
    seen = set()
    for name, entries in addrs.items():
        st = stats.get(name)
        if not st or not st.isup:
            continue
        low = name.casefold()
        if any(tok in low for tok in _VIRTUAL_IF_TOKENS):
            continue
        for entry in entries:
            if entry.family != socket.AF_INET:
                continue
            try:
                ip = ipaddress.IPv4Address(entry.address)
            except ValueError:
                continue
            if (
                not ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip in _CGNAT
                or ip in _BENCH
            ):
                continue
            s_ip = str(ip)
            if s_ip in seen:
                continue
            seen.add(s_ip)
            # Prefer real LAN (192.168/10) and Ethernet/Wi-Fi adapters
            rank = 0
            if s_ip == primary_ip:
                rank -= 10
            if any(k in low for k in ("wi-fi", "wlan", "无线", "以太网", "ethernet")):
                rank -= 5
            if s_ip.startswith("192.168."):
                rank -= 2
            items.append((rank, name, s_ip))

    items.sort(key=lambda x: (x[0], x[1].casefold()))
    return [(name, ip) for _, name, ip in items]


def mobile_yaml(raw_yaml):
    """Strip Windows-only .exe process rules while preserving all domain/IP/GEOSITE rules."""
    obj = yaml.safe_load(raw_yaml)
    if not isinstance(obj, dict):
        return raw_yaml
    rps = obj.get("rule-providers")
    if isinstance(rps, dict):
        for name, cfg in rps.items():
            if not (isinstance(cfg, dict) and cfg.get("type") == "inline"):
                continue
            pl = cfg.get("payload")
            if not isinstance(pl, list):
                continue
            kept = [
                line
                for line in pl
                if isinstance(line, str) and "PROCESS-NAME," not in line
            ]
            cfg["payload"] = kept or ["DOMAIN,anchorhop-empty-set.invalid"]
    meta = obj.get("x-anchorhop")
    if isinstance(meta, dict) and isinstance(meta.get("rows"), list):
        meta["rows"] = [
            r
            for r in meta["rows"]
            if isinstance(r, list) and len(r) == 3 and r[0] not in ("PROCESS-NAME", "PAIR")
        ]
    return "# AnchorHop-5 mobile\n" + yaml.safe_dump(
        obj, allow_unicode=True, sort_keys=False, width=4096
    )


def _is_private_client(addr):
    try:
        ip = ipaddress.ip_address(addr)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


def current_program_path():
    return str(Path(sys.executable).resolve())


def _netsh_path():
    return str(Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "netsh.exe")


def _parse_netsh_rules(text):
    blocks = []
    cur = {}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or set(line) <= {"-"}:
            if cur:
                blocks.append(cur)
                cur = {}
            continue
        if ":" in line:
            k, _, v = line.partition(":")
            cur[k.strip().casefold()] = v.strip()
    if cur:
        blocks.append(cur)
    return blocks


def _decode_console(raw):
    if not raw:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("mbcs", errors="ignore")


def firewall_status(exe_path=None):
    """Check whether Windows Firewall already has an enabled TCP Inbound Allow rule for exe_path."""
    target = str(Path(exe_path or current_program_path()).resolve()).casefold()
    netsh = _netsh_path()
    for rule_name in (FW_RULE_NAME, "AnchorHop · by A-run"):
        try:
            r = subprocess.run(
                [netsh, "advfirewall", "firewall", "show", "rule", f"name={rule_name}", "verbose"],
                capture_output=True,
                timeout=4,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception:
            continue
        if r.returncode != 0:
            continue
        text = r.stdout if isinstance(r.stdout, str) else _decode_console(r.stdout)
        for blk in _parse_netsh_rules(text):
            prog = (blk.get("program") or blk.get("程序") or "").strip().casefold()
            enabled = (blk.get("enabled") or blk.get("已启用") or "").casefold()
            direction = (blk.get("direction") or blk.get("方向") or "").casefold()
            action = (blk.get("action") or blk.get("操作") or "").casefold()
            proto = (blk.get("protocol") or blk.get("协议") or "").casefold()
            if (
                prog == target
                and enabled in ("yes", "是")
                and direction in ("in", "入", "入站")
                and action in ("allow", "允许")
                and proto in ("tcp", "any", "任何")
            ):
                return True, f"Windows 防火墙已放行入站（规则：{rule_name}）"
    return False, "Windows 防火墙尚未放行局域网入站，建议点右侧「一键放行防火墙」"


def allow_firewall(exe_path=None):
    """Prompt UAC once to create/update a LocalSubnet-scoped TCP Inbound allow rule via netsh."""
    exe = Path(exe_path or current_program_path()).resolve()
    exe_str = str(exe)
    if not exe.is_file() or exe.suffix.lower() != ".exe":
        raise Problem("未定位到有效的可执行文件路径。")
    if any(ch in exe_str for ch in '"\r\n&|<>^%'):
        raise Problem("程序路径包含不安全字符，无法自动写入防火墙规则。")
    netsh = _netsh_path()
    # Check whether our dedicated rule already exists
    exists = False
    try:
        chk = subprocess.run(
            [netsh, "advfirewall", "firewall", "show", "rule", f"name={FW_RULE_NAME}"],
            capture_output=True,
            timeout=4,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        exists = chk.returncode == 0
    except Exception:
        exists = False

    if exists:
        params = (
            f'advfirewall firewall set rule name="{FW_RULE_NAME}" '
            f'new program="{exe_str}" dir=in action=allow protocol=TCP '
            f"remoteip=localsubnet profile=private,public enable=yes"
        )
    else:
        params = (
            f'advfirewall firewall add rule name="{FW_RULE_NAME}" '
            f'dir=in action=allow program="{exe_str}" protocol=TCP '
            f"remoteip=localsubnet profile=private,public enable=yes"
        )

    class _SHELLEXECUTEINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD),
            ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    info = _SHELLEXECUTEINFO()
    info.cbSize = ctypes.sizeof(_SHELLEXECUTEINFO)
    info.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
    info.lpVerb = "runas"
    info.lpFile = netsh
    info.lpParameters = params
    info.nShow = 0  # SW_HIDE
    ok = ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info))
    if not ok:
        raise Problem("已取消管理员授权，或系统拒绝了防火墙规则写入。")
    if info.hProcess:
        try:
            ctypes.windll.kernel32.WaitForSingleObject(info.hProcess, 15000)
        finally:
            ctypes.windll.kernel32.CloseHandle(info.hProcess)
    allowed, msg = firewall_status(exe_str)
    if not allowed:
        raise Problem("防火墙规则未确认生效，请检查 Windows 安全中心或以管理员身份重试。")
    return msg


class LanShare:
    """Ephemeral LAN HTTP server for QR mobile config import (up to max_fetches within timeout)."""

    def __init__(
        self,
        body,
        title,
        host_ip,
        timeout=90,
        userinfo="",
        allowed_ips=None,
        max_fetches=3,
    ):
        clean = sanitize_profile_name(title)
        if not clean or not 10 <= timeout <= 180:
            raise Problem("局域网分享参数无效。")
        try:
            ip_obj = ipaddress.IPv4Address(host_ip)
        except ValueError:
            raise Problem("请选择有效的局域网 IPv4 地址。") from None
        if (
            not ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_unspecified
            or ip_obj.is_multicast
        ):
            raise Problem("仅允许绑定到局域网私有 IPv4 地址。")
        if allowed_ips is not None and str(ip_obj) not in set(allowed_ips):
            raise Problem("所选局域网地址已失效，请刷新网卡列表。")

        safe_userinfo = (
            userinfo.strip()
            if isinstance(userinfo, str)
            and re.fullmatch(
                r"(?:upload|download|total|expire)=\d+(?:;\s*(?:upload|download|total|expire)=\d+)*",
                userinfo.strip(),
            )
            else ""
        )
        raw = body.encode("utf-8") if isinstance(body, str) else bytes(body)
        encoded = parse.quote(clean, safe="._-")
        ascii_fallback = (
            re.sub(r"[^A-Za-z0-9._-]+", "_", clean).strip("._-") or "AnchorHop"
        )
        self.title = clean
        self.host_ip = str(ip_obj)
        self.token = secrets.token_urlsafe(12)
        self.path = f"/{self.token}/{ascii_fallback}.yaml"
        self.max_fetches = max(1, int(max_fetches))
        self.fetch_count = 0
        self._lock = threading.Lock()
        self.done = threading.Event()
        self.stopped = threading.Event()
        self.fetched_by = ""
        self.deadline = time.monotonic() + timeout

        share = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _validate(self):
                if share.stopped.is_set() or time.monotonic() >= share.deadline:
                    self.send_error(404)
                    return False
                if not _is_private_client(self.client_address[0]):
                    self.send_error(403)
                    return False
                req_path = self.path.split("?", 1)[0]
                if req_path != share.path or "Origin" in self.headers:
                    self.send_error(404)
                    return False
                with share._lock:
                    if share.fetch_count >= share.max_fetches:
                        self.send_error(404)
                        return False
                return True

            def _send_headers(self):
                self.send_response(200)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header(
                    "Content-Disposition",
                    f'attachment; filename="{ascii_fallback}.yaml"; filename*=UTF-8\'\'{encoded}.yaml',
                )
                if safe_userinfo:
                    self.send_header("Subscription-Userinfo", safe_userinfo)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()

            def do_HEAD(self):
                if self._validate():
                    self._send_headers()

            def do_GET(self):
                if not self._validate():
                    return
                self._send_headers()
                self.wfile.write(raw)
                with share._lock:
                    share.fetch_count += 1
                    share.fetched_by = str(self.client_address[0])
                    if share.fetch_count >= share.max_fetches:
                        share.done.set()

        class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            allow_reuse_address = False
            daemon_threads = True

            def get_request(self):
                conn, addr = super().get_request()
                conn.settimeout(5)
                return conn, addr

        try:
            self._srv = Server((self.host_ip, 0), Handler)
        except OSError as exc:
            raise Problem("局域网端口绑定失败，请检查网卡状态或防火墙。") from exc
        self._srv.timeout = 0.3
        self.port = self._srv.server_port
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        with self._srv:
            while (
                not self.done.is_set()
                and not self.stopped.is_set()
                and time.monotonic() < self.deadline
            ):
                self._srv.handle_request()
        self.stopped.set()

    @property
    def url(self):
        return f"http://{self.host_ip}:{self.port}{self.path}"

    @property
    def deeplink(self):
        return (
            "flclash://install-config?url="
            + parse.quote(self.url, safe="")
            + "&name="
            + parse.quote(self.title, safe="")
        )

    def remaining(self):
        return max(0, int(round(self.deadline - time.monotonic())))

    def stop(self):
        self.stopped.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)

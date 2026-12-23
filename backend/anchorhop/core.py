import concurrent.futures as futures
import http.server
import ipaddress
import os
import re
import secrets
import socket
import subprocess
import threading
import time
import urllib.parse as parse
import winreg
from datetime import datetime
from pathlib import Path

from .rules import Problem, https

NAME = "AnchorHop"
BASE = Path(os.environ["LOCALAPPDATA"]) / NAME
RELEASES = "https://github.com/concord-net/FlClash/releases"


def public(url):
    s = url.strip()
    if not s:
        return ""
    if "://" not in s:
        s = "https://" + s
    if (
        not https(s)
        or parse.urlsplit(s).path not in ("", "/")
        or len(s) > 450
        or "?" in s
        or re.search(r"(?i)/(?:api|subscribe|token|sub)(?:/|$)", s)
    ):
        raise Problem("请填不带路径的公开 HTTPS 主页，不含账号、查询参数或订阅令牌。")
    return s


def conn(s):
    s = s.strip()
    if "://" in s and not s.lower().startswith("socks5://"):
        raise Problem("目前只支持 SOCKS5。")
    s = re.sub("(?i)^socks5://", "", s)
    if re.match(r"^\d+\.\d+\.\d+\.\d+:\d+:", s):
        ip, port, u, pwd = s.split(":", 3)
    else:
        auth, addr = s.rsplit("@", 1)
        ip, port = addr.rstrip("/").split(":")
        u, pwd = [parse.unquote(k) for k in auth.split(":", 1)]
    ipaddress.IPv4Address(ip)
    if not (1 <= int(port) <= 65535 and u and pwd):
        raise ValueError()
    return ip, port, u, pwd


def client():
    candidates = []
    try:
        cmd = winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"flclash\shell\open\command")
        candidates.append(
            Path(cmd.split('"')[1] if cmd.startswith('"') else cmd.split(" %")[0])
        )
    except Exception:
        pass
    for loc in [
        Path(os.environ["ProgramFiles"]),
        Path(os.environ["LOCALAPPDATA"]) / "Programs",
    ]:
        candidates.append(loc / "FlClash" / "FlClash.exe")
    return next(
        (p for p in candidates if p.name.lower() == "flclash.exe" and p.is_file()), None
    )


def sanitize_profile_name(name):
    if not isinstance(name, str):
        raise Problem("配置名称无效")
    s = name.strip()
    if not s:
        return ""
    if (
        len(s) > 60
        or s in (".", "..")
        or any(ord(c) < 32 for c in s)
        or re.search(r'[<>:"/\\|?*]', s)
    ):
        raise Problem('配置名称不能包含 \\ / : * ? " < > | 或控制字符（最多 60 字）。')
    return s


def store_yaml(body, profile_name=""):
    d = BASE / "Profiles"
    d.mkdir(parents=True, exist_ok=True)
    clean = sanitize_profile_name(profile_name) if profile_name else ""
    if clean:
        candidate = d / (clean + ".yaml")
        if candidate.exists():
            candidate = d / (
                clean + "-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".yaml"
            )
        path = candidate
    else:
        path = d / (
            "AnchorHop-"
            + datetime.now().strftime("%Y%m%d-%H%M%S")
            + "-"
            + secrets.token_hex(2)
            + ".yaml"
        )
    with path.open("x", encoding="utf8", newline="\n") as f:
        f.write(body)
    return path


def serve(body, title, timeout=150, userinfo=""):
    clean = sanitize_profile_name(title)
    if not clean or not 0 < timeout <= 150:
        raise Problem("导入参数无效")
    safe_userinfo = (
        userinfo.strip()
        if isinstance(userinfo, str)
        and re.fullmatch(
            r"(?:upload|download|total|expire)=\d+(?:;\s*(?:upload|download|total|expire)=\d+)*",
            userinfo.strip(),
        )
        else ""
    )
    encoded = parse.quote(clean, safe="._-")
    ascii_fallback = re.sub(r"[^A-Za-z0-9._-]+", "_", clean).strip("._-") or "AnchorHop"
    end = time.monotonic() + timeout
    key = "/" + secrets.token_urlsafe(32) + "/" + encoded + ".yaml"
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if (
                time.monotonic() >= end
                or self.path != key
                or self.headers.get_all("Host") != [self.server.server_name_local]
                or "Origin" in self.headers
                or done.is_set()
            ):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header(
                "Content-Disposition",
                f'attachment; filename="{ascii_fallback}.yaml"; filename*=UTF-8\'\'{encoded}.yaml',
            )
            if safe_userinfo:
                self.send_header("Subscription-Userinfo", safe_userinfo)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

    class Local(http.server.HTTPServer):
        allow_reuse_address = False

        def get_request(self):
            c, addr = super().get_request()
            c.settimeout(4)
            return c, addr

    srv = Local(("127.0.0.1", 0), Handler)
    srv.timeout = 0.35
    srv.server_name_local = "127.0.0.1:" + str(srv.server_port)

    def loop():
        with srv:
            while not done.is_set() and time.monotonic() < end:
                srv.handle_request()

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return "http://" + srv.server_name_local + key, done, t


def send_profile(path, exe, display_name="", userinfo=""):
    if (
        not client()
        or exe.resolve() != client().resolve()
        or path.resolve().parent != (BASE / "Profiles").resolve()
        or path.suffix != ".yaml"
    ):
        raise Problem("仅支持本地生成的配置和已检测客户端")
    label = sanitize_profile_name(display_name or path.stem) or "AnchorHop"
    url, done, t = serve(path.read_bytes(), label, userinfo=userinfo)
    deeplink = (
        "flclash://install-config?url="
        + parse.quote(url, safe="")
        + "&name="
        + parse.quote(label, safe="")
    )
    subprocess.Popen([str(exe), deeplink], cwd=exe.parent)
    return done, t


def openport(n):
    try:
        with socket.create_connection(("127.0.0.1", n), timeout=1):
            return True
    except OSError:
        return False


def port_app(n):
    import ctypes as ct
    from ctypes import wintypes as wt

    try:
        query = ct.WinDLL("iphlpapi").GetExtendedTcpTable
        size = wt.DWORD()
        query(None, ct.byref(size), False, 2, 3, 0)
        buf = ct.create_string_buffer(size.value)
        if query(buf, ct.byref(size), False, 2, 3, 0):
            return ""
        kernel = ct.WinDLL("kernel32")
        kernel.OpenProcess.restype = wt.HANDLE
        kernel.QueryFullProcessImageNameW.argtypes = [
            wt.HANDLE,
            wt.DWORD,
            wt.LPWSTR,
            ct.POINTER(wt.DWORD),
        ]
        kernel.CloseHandle.argtypes = [wt.HANDLE]
        for i in range(wt.DWORD.from_buffer(buf).value):
            _, addr, port, _, _, pid = (wt.DWORD * 6).from_buffer(buf, 4 + 24 * i)
            if addr not in (0, 0x0100007F) or socket.ntohs(port & 65535) != n:
                continue
            handle = kernel.OpenProcess(0x1000, False, pid)
            if not handle:

                class Entry(ct.Structure):
                    _fields_ = [
                        ("size", wt.DWORD),
                        ("usage", wt.DWORD),
                        ("pid", wt.DWORD),
                        ("heap", ct.c_size_t),
                        ("module", wt.DWORD),
                        ("threads", wt.DWORD),
                        ("parent", wt.DWORD),
                        ("priority", wt.LONG),
                        ("flags", wt.DWORD),
                        ("name", wt.WCHAR * 260),
                    ]

                kernel.CreateToolhelp32Snapshot.restype = wt.HANDLE
                snap = kernel.CreateToolhelp32Snapshot(2, 0)
                if snap == wt.HANDLE(-1).value:
                    continue
                try:
                    item = Entry()
                    item.size = ct.sizeof(item)
                    ok = kernel.Process32FirstW(wt.HANDLE(snap), ct.byref(item))
                    while ok:
                        if item.pid == pid:
                            return item.name
                        ok = kernel.Process32NextW(wt.HANDLE(snap), ct.byref(item))
                finally:
                    kernel.CloseHandle(snap)
                continue
            try:
                path = ct.create_unicode_buffer(2048)
                length = wt.DWORD(2048)
                if kernel.QueryFullProcessImageNameW(handle, 0, path, ct.byref(length)):
                    return Path(path.value).name
            finally:
                kernel.CloseHandle(handle)
    except Exception:
        pass
    return ""


def _classify_curl(rc, stderr):
    err = (stderr or "").lower()
    if rc == 6 or "could not resolve" in err:
        return "DNS 解析失败"
    if rc == 7 or "failed to connect" in err or "refused" in err:
        return "连接被拒绝"
    if rc == 28 or "timed out" in err:
        return "连接超时"
    if rc in (35, 60) or "ssl" in err or "tls" in err or "schannel" in err:
        return "TLS 握手失败"
    if rc == 56 or "proxy" in err or "recv failure" in err or "reset" in err:
        return "代理通道中断"
    if rc == 22:
        return "远端拒绝响应"
    return "请求失败"


def probe_detail(port, target, ip=False):
    curl = Path(os.environ["SYSTEMROOT"]) / "System32" / "curl.exe"
    args = [
        str(curl),
        "-q",
        "-sS",
        "--max-time",
        "10",
        "--noproxy",
        "localhost",
        "--proxy",
        "http://127.0.0.1:" + str(port),
    ]
    if ip:
        args += ["-f", "--max-filesize", "100"]
    else:
        args += ["-o", "NUL", "-w", "%{http_code}"]
    try:
        r = subprocess.run(
            args + [target],
            capture_output=True,
            timeout=13,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if r.returncode:
            return "", _classify_curl(
                r.returncode, r.stderr.decode("utf-8", errors="ignore")
            )
        value = r.stdout.decode("utf-8", errors="ignore").strip()
        if ip:
            try:
                return str(ipaddress.ip_address(value)), ""
            except ValueError:
                return "", "出口地址格式异常"
        if re.fullmatch("[1-5][0-9]{2}", value):
            return value, ""
        return "", "响应码异常"
    except subprocess.TimeoutExpired:
        return "", "连接超时"
    except Exception:
        return "", "检测工具异常"


def probe(port, target, ip=False):
    return probe_detail(port, target, ip)[0]


def diagnose(port, expected):
    app = port_app(port)
    if app and app.lower() not in ("flclashcore.exe", "flclash.exe"):
        return f"{port} 由 {app} 监听。请填写 FlClash 的实际混合端口，未向其他程序发送请求。"
    if not openport(port):
        return "端口未监听。先启动 FlClash，检查混合端口，确认没有其他客户端占用。"
    checks = [
        ("出口 A", "https://api.ipify.org", True),
        ("出口 B", "https://api4.ipify.org", True),
        ("IPv6", "https://api6.ipify.org", True),
        ("百度", "https://www.baidu.com/", False),
        ("Google", "https://www.google.com/generate_204", False),
        ("YouTube", "https://www.youtube.com/robots.txt", False),
        ("ChatGPT", "https://chatgpt.com/robots.txt", False),
    ]
    with futures.ThreadPoolExecutor(7) as pool:
        rows = list(pool.map(lambda x: probe(port, *x[1:]), checks))
    summary = (
        "两次 IPv4 出口与预期相符"
        if expected and rows[0] == rows[1] == expected
        else "出口不符或未验证，先不要登录重要账号"
    )
    if rows[2]:
        summary += "。发现 IPv6 出口，请另行核实"
    details = [
        k[0] + "  " + (("HTTP " if i >= 3 else "") + r if r else "未取得结果")
        for i, (k, r) in enumerate(zip(checks, rows))
    ]
    return (
        (app or "端口归属未确认")
        + "  /  "
        + summary
        + "\n"
        + "   ·   ".join(details[:3])
        + "\n"
        + "   ·   ".join(details[3:])
        + "\n只测指定端口。HTTP 403 等表示站点拒绝请求，百度可访问不等于直连。"
    )

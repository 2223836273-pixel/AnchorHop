import winreg, ctypes as c, subprocess, win32api, re
from pathlib import Path
from .models import Blocked

PFN = "Microsoft.WindowsStore_8wekyb3d8bbwe"
SYSTEM = Path(win32api.GetSystemDirectory())
KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"


def query(*args):
    return subprocess.check_output(
        args,
        timeout=6,
        creationflags=subprocess.CREATE_NO_WINDOW,
        stderr=subprocess.DEVNULL,
    ).decode("oem", "replace")


def settings():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:

        def get(n, d):
            try:
                return winreg.QueryValueEx(k, n)[0]
            except FileNotFoundError:
                return d

        return dict(
            enabled=bool(get("ProxyEnable", 0)),
            server=get("ProxyServer", ""),
            pac=get("AutoConfigURL", ""),
        )


def port(s):
    m = re.fullmatch(
        r"(?i)(?:http://)?(?:127\.0\.0\.1|localhost):(\d{1,5})", s["server"]
    )
    return int(m[1]) if m else None


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_ENDPOINT_RE = re.compile(
    r"(?i)(?:(?:https?|socks[45]?h?)=)?(?:(?:https?|socks[45]?h?)://)?"
    r"(?P<host>\[[^\]]+\]|localhost|(?:\d{1,3}\.){3}\d{1,3}|[a-z0-9.-]+):(?P<port>\d{1,5})"
)


def parse_proxy_endpoints(server):
    """Parse ProxyServer into ([(host, port), ...], all_loopback).

    Returns ([], False) if empty or unparseable; treats any non-loopback host as non-local.
    """
    text = str(server or "").strip()
    if not text:
        return [], False
    parts = [p.strip() for p in text.split(";") if p.strip()]
    endpoints = []
    for part in parts:
        m = _ENDPOINT_RE.fullmatch(part)
        if not m:
            return [], False
        host = m.group("host").strip("[]").lower()
        p = int(m.group("port"))
        if not 0 < p <= 65535:
            return [], False
        endpoints.append((host, p))
    if not endpoints:
        return [], False
    all_local = all(h in _LOOPBACK_HOSTS for h, _ in endpoints)
    return endpoints, all_local


def refresh_wininet():
    """Notify running apps of WinINet proxy changes (39=SETTINGS_CHANGED, 37=REFRESH)."""
    for flag in (39, 37):
        c.windll.wininet.InternetSetOptionW(None, flag, None, 0)


def apply_stale(effect, restore=False):
    before = effect["before"]
    after = effect["after"]
    expected = after if restore else before
    target = before if restore else after
    if before.get("pac"):
        raise Blocked("存在 PAC 自动配置，保守跳过未修改")
    if settings() != expected:
        raise Blocked("系统代理设置已发生变化，未覆盖")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, int(bool(target["enabled"])))
        winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, str(target["server"]))
        refresh_wininet()
        if settings() != target:
            winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, int(bool(expected["enabled"])))
            winreg.SetValueEx(k, "ProxyServer", 0, winreg.REG_SZ, str(expected["server"]))
            refresh_wininet()
            raise Blocked("系统代理写入回读不一致，已还原")


def winhttp():
    class Info(c.Structure):
        _fields_ = [
            ("access", c.c_uint32),
            ("proxy", c.c_void_p),
            ("exclude", c.c_void_p),
        ]

    data = Info()
    if not c.windll.winhttp.WinHttpGetDefaultProxyConfiguration(c.byref(data)):
        return "未知"
    for p in (data.proxy, data.exclude):
        if p:
            c.windll.kernel32.GlobalFree(c.c_void_p(p))
    return "直连" if data.access == 1 else "已配置"


def exempt():
    output = query(SYSTEM / "CheckNetIsolation.exe", "LoopbackExempt", "-s")
    return bool(re.search(r"(?i)(?<![\w.])" + re.escape(PFN) + r"(?![\w.])", output))


def change(effect, restore=False):
    before = effect["settings"]
    expected = dict(before, enabled=not restore)
    if not port(before) or before["pac"] or settings() != expected:
        raise Blocked("代理设置已变化或存在 PAC，未覆盖")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, int(restore))
        for flag in (39, 37):
            c.windll.wininet.InternetSetOptionW(None, flag, None, 0)
        if settings() != dict(before, enabled=restore):
            winreg.SetValueEx(k, "ProxyEnable", 0, winreg.REG_DWORD, int(not restore))
            raise Blocked("系统代理回读失败")

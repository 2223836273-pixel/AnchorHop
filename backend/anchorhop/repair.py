import re
import socket
import time
import winreg

import psutil

from .control import close_one, mixed, read_api
from .core import BASE, port_app
from .live import HOME, atomic

PREF = BASE / "reconnect-v1.txt"


def endpoint(r):
    m = r.get("metadata") or {}
    proc = (
        (m.get("process") or m.get("processPath") or "")
        .replace("\\", "/")
        .split("/")[-1]
    )
    host = (
        (m.get("host") or m.get("sniffHost") or m.get("destinationIP") or "")
        .lower()
        .rstrip(".")
    )
    return proc.casefold(), host, str(m.get("destinationIP") or "")


def match(t, r):
    k, v = t[:2]
    v = v.casefold()
    p, h, ip = endpoint(r)
    if k == "PROCESS-NAME":
        return p == v
    if k == "PAIR":
        return p + "|" + h == v
    if k == "DOMAIN":
        return h == v
    if k == "DOMAIN-SUFFIX":
        return h == v or h.endswith("." + v)
    return k == "IP-CIDR" and h == v.removesuffix("/32")


def fingerprint(r):
    m = r["metadata"]
    return (
        str(r["id"]),
        r["start"],
        endpoint(r),
        m.get("sourcePort"),
        m.get("destinationPort"),
    )


def capture(targets, home=HOME):
    return {
        fingerprint(r)
        for r in read_api("/connections", home).get("connections") or []
        if r.get("id") and r.get("start") and any(match(t, r) for t in targets)
    }


def ready(home=HOME):
    cfg = read_api("/configs", home)
    port = cfg.get("mixed-port")
    if not isinstance(port, int) or not 0 < port <= 65535:
        raise ValueError("混合代理端口未开启。")
    if port_app(port).lower() != "flclashcore.exe":
        raise ValueError("代理端口未就绪或被占用。")
    with socket.create_connection(("127.0.0.1", port), timeout=1) as s:
        s.sendall(b"\x05\x01\x00")
        if s.recv(1) != b"\x05" or s.recv(1) != b"\x00":
            raise ValueError("代理握手失败或需要认证。")
    return port, cfg


def disconnect(targets, old, home=HOME):
    if not old:
        return "没有匹配的旧连接。请重新发起访问。"
    port, cfg = ready(home)
    current = capture(targets, home)
    left = old & current
    n = 0
    for count, item in enumerate(sorted(left, key=lambda x: x[0])):
        if count:
            current = capture(targets, home)
        if item in current:
            n += int(close_one(item[0], home))
    time.sleep(0.45)
    now = capture(targets, home)
    return f"断开请求已接受 {n} 条，旧连接剩余 {len(now & old)} 条。" + (
        "检测到新连接。" if now - old else "未见新连接，请刷新或重开软件。"
    )


def local_checks(t, port):
    notes = []
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        ) as key:
            if winreg.QueryValueEx(key, "ProxyEnable")[0]:
                ports = re.findall(
                    r"(?:127\.0\.0\.1|localhost):(\d+)",
                    winreg.QueryValueEx(key, "ProxyServer")[0],
                    re.I,
                )
                if any(int(x) != port for x in ports):
                    notes.append("系统代理端口与 FlClash 不同，请检查。")
    except OSError:
        pass
    if t[0] in ("PAIR", "PROCESS-NAME"):
        proc = t[1].split("|")[0].lower()
        ids = {
            p.pid
            for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower() == proc
        }
        if not ids:
            notes.append("未发现同名进程。")
        sockets = [
            s
            for s in psutil.net_connections(kind="tcp")
            if s.pid in ids and s.raddr and s.raddr.ip in ("127.0.0.1", "::1")
        ]
        waiting = sum(
            s.status == "CLOSE_WAIT" and s.raddr.port == port for s in sockets
        )
        stuck = {
            s.raddr.port
            for s in sockets
            if s.status == "SYN_SENT" and s.raddr.port != port
        }
        if waiting:
            notes.append(f"该软件有 {waiting} 条连接等待关闭，单次采样无法判定故障。")
        if stuck:
            notes.append(
                "该软件正在尝试其他本地端口 "
                + ", ".join(map(str, sorted(stuck)[:5]))
                + "，请核对软件代理。"
            )
    return notes


def diagnose(t, fix=False):
    deadline = time.monotonic() + (6 if fix else 0)
    waited = False
    while True:
        try:
            port, cfg = ready()
            old = capture([t])
            break
        except (ValueError, OSError):
            if time.monotonic() >= deadline:
                raise
            waited = True
            time.sleep(0.65)
    notes = [f"本机代理 {port} 已响应，当前范围有 {len(old)} 条连接。"]
    if port != mixed():
        notes.append("设置端口与内核不同，请核对 FlClash。")
    if str(cfg.get("mode", "")).lower() != "rule":
        notes.append("当前非规则模式，分流可能无效。")
    try:
        notes += local_checks(t, port)
    except Exception:
        notes.append("部分系统连接不可读取。")
    if fix:
        notes.append(
            "代理已恢复响应，保留新连接。请重新访问。"
            if waited
            else disconnect([t], old)
        )
    return "\n".join(notes)


def set_auto(enabled):
    if type(enabled) != bool:
        raise ValueError()
    atomic(PREF, b"1" if enabled else b"0")


def auto_enabled():
    try:
        return PREF.read_bytes() == b"1"
    except OSError:
        return False


def change_targets(before, after):
    a = {(k, v.casefold()): w for k, v, w in before}
    b = {(k, v.casefold()): w for k, v, w in after}
    return [t for t in a.keys() | b.keys() if a.get(t) != b.get(t)]


def effective(rows, r):
    for kind in ("PAIR", "DOMAIN", "IP-CIDR", "DOMAIN-SUFFIX", "PROCESS-NAME"):
        for row in rows:
            if row[0] == kind and match(row, r):
                return row[2]


def clean_error(e):
    return (
        str(e)
        if type(e) == ValueError and len(str(e)) < 48
        else "本机代理暂不可用，请检查内核和控制器。"
    )

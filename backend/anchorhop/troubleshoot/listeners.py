import socket, ssl, http.client, psutil
from urllib.parse import urlsplit
from .. import control, core
from . import win_proxy
from .models import Blocked

HOST = "127.0.0.1"
TARGET = "https://chatgpt.com/backend-api/codex/models"


def config():
    try:
        return control.read_api("/configs") or {}
    except Exception:
        return {}


def tcp(port, host=HOST):
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def handshake(port, host=HOST):
    try:
        with socket.create_connection((host, port), timeout=2) as s:
            s.sendall(b"\x05\x01\x00")
            reply = bytearray()
            while len(reply) < 2:
                chunk = s.recv(2 - len(reply))
                if not chunk:
                    return False
                reply.extend(chunk)
            return reply == b"\x05\x00"
    except OSError:
        return False


def probe(port, target=TARGET, host=HOST):
    u = urlsplit(target)
    if u.scheme != "https" or u.username or not u.hostname:
        raise Blocked("探活地址无效")
    conn = http.client.HTTPSConnection(
        host, port, timeout=6, context=ssl.create_default_context()
    )
    try:
        conn.set_tunnel(u.hostname, u.port or 443)
        conn.request(
            "GET",
            u.path or "/",
            headers={"User-Agent": "AnchorHop/1.4", "Accept": "*/*"},
        )
        code = conn.getresponse().status
        return code in (401, 403) or 200 <= code < 400, f"HTTP {code}"
    except TimeoutError:
        return False, "连接超时"
    except ConnectionRefusedError:
        return False, "连接被拒绝"
    except ssl.SSLError:
        return False, "TLS 握手失败"
    except (OSError, http.client.HTTPException) as exc:
        return False, "代理认证失败 407" if "407" in str(exc) else "代理请求失败"
    finally:
        conn.close()


def candidates():
    ports = {
        "控制器": config().get("mixed-port"),
        "偏好": control.options().get("mixed-port"),
    }
    s = win_proxy.settings()
    if s["enabled"]:
        ports["系统代理"] = win_proxy.port(s)
    out = {}
    for c in psutil.net_connections("tcp4"):
        if (
            c.status != psutil.CONN_LISTEN
            or c.laddr.ip not in (HOST, "0.0.0.0")
            or not c.pid
        ):
            continue
        try:
            name = psutil.Process(c.pid).name().lower()
        except psutil.AccessDenied:
            name = (core.port_app(c.laddr.port) or "").casefold()
            if name != "flclashcore.exe":
                continue
        except psutil.Error:
            continue
        if name not in ("flclashcore.exe", "mihomo.exe", "clash.exe", "clash-meta.exe"):
            continue
        port = c.laddr.port
        if handshake(port):
            out[port] = dict(
                port=port,
                pid=c.pid,
                process=name,
                sources=[k for k, v in ports.items() if v == port],
            )
    return list(out.values())

"""Local FlClash preferences, monitoring and scoped connection close."""

import http.client
import json
import re
import secrets
import socket
from datetime import datetime

from .core import port_app
from .live import HOME, apps, atomic
from .rules import Problem


def read_pref(home=HOME):
    p = home / "shared_preferences.json"
    old = p.read_bytes() if p.exists() else None
    top = json.loads(old.decode("utf-8-sig")) if old is not None else {}
    if not isinstance(top, dict) or not isinstance(
        top.get("flutter.config", "{}"), str
    ):
        raise Problem("FlClash 设置格式不兼容，未写入。")
    settings = json.loads(top.get("flutter.config", "{}"))
    opts = settings.get("patchClashConfig", {})
    if not isinstance(opts, dict):
        raise Problem("未识别的 FlClash 设置。")
    return p, old, top, settings, opts


def options(home=HOME):
    try:
        return read_pref(home)[4]
    except Exception:
        return {}


def local_port(v):
    found = re.fullmatch(r"127\.0\.0\.1:(\d{1,5})", str(v))
    if found and 0 < int(found[1]) <= 65535:
        return int(found[1])


def control_info(home=HOME):
    opts = options(home)
    return local_port(opts.get("external-controller")), opts.get("secret", "")


def mixed(home=HOME):
    n = options(home).get("mixed-port")
    return n if isinstance(n, int) and 0 < n <= 65535 else 7890


def is_open():
    return any(n.casefold() in ("flclash.exe", "flclashcore.exe") for n, _ in apps())


def free(port):
    try:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False


def prepare(home=HOME):
    if is_open():
        raise Problem(
            "请先在托盘正常退出 FlClash。检测到退出后会继续，不会强制结束进程。"
        )
    p, old, top, settings, opts = read_pref(home)
    if old is None and (home / "database.sqlite").exists():
        raise Problem("已有数据库但缺失偏好文件，先启动一次 FlClash 再正常退出。")
    if top.get("flutter.version", 1) != 1:
        raise Problem("请先用 FlClash 完成版本迁移。")
    port = local_port(opts.get("external-controller"))
    if opts.get("external-controller") and not port:
        raise Problem("检测到非本机控制器，未修改。仅支持回环地址。")
    if not port:
        port = next(
            (i for i in range(9090, 9190) if i != opts.get("mixed-port") and free(i)),
            None,
        )
        if not port:
            raise Problem("未发现可用的本机控制端口。")
    if port == opts.get("mixed-port") or not free(port):
        raise Problem(
            "控制器端口 " + str(port) + " 已占用。请先处理冲突，未关闭其他程序。"
        )
    opts.update(
        {
            "external-controller": "127.0.0.1:" + str(port),
            "external-controller-cors": False,
            "secret": opts.get("secret") or secrets.token_urlsafe(32),
        }
    )
    settings["patchClashConfig"] = opts
    top["flutter.config"] = json.dumps(
        settings, ensure_ascii=False, separators=(",", ":")
    )
    if is_open() or (p.read_bytes() if p.exists() else None) != old:
        raise Problem("设置正在变化，未写入。请退出客户端后重试。")
    if old is not None:
        backup = (
            home
            / "AnchorHop-settings-backup"
            / (
                "preferences-"
                + datetime.now().strftime("%Y%m%d-%H%M%S")
                + "-"
                + secrets.token_hex(3)
                + ".json"
            )
        )
        atomic(backup, old)
    expected = json.dumps(top, ensure_ascii=False, separators=(",", ":")).encode("utf8")
    atomic(p, expected)
    if control_info(home) != (port, opts["secret"]):
        if p.read_bytes() == expected:
            if old is None:
                p.unlink()
            else:
                atomic(p, old)
        raise Problem("偏好设置回读失败，请检查备份与文件权限。")
    return port


def read_api(endpoint, home=HOME):
    if endpoint not in ("/connections", "/configs", "/proxies"):
        raise ValueError("只允许读取监控信息。")
    return _request(endpoint, home)


def close_one(cid, home=HOME):
    if not re.fullmatch(
        r"[0-9]{1,20}|[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", cid
    ):
        raise ValueError("连接编号无效。")
    return _request("/connections/" + cid, home, True)


def _request(endpoint, home, closing=False, method="GET", payload=None):
    from urllib.parse import quote, urlencode

    from .rules import TEST

    from .live import active_names, metadata

    allowed_groups = {"订阅中转"}
    if home == HOME:
        try:
            roles = metadata().get("roles", {})
            for key in ("relay_selector", "main_selector", "subscription_selector"):
                val = roles.get(key)
                if val:
                    allowed_groups.add(val)
            allowed_groups.add(active_names()["relay"])
        except Exception:
            pass
    relay_paths = {"/proxies/" + quote(g, safe="") for g in allowed_groups if g}
    delay = "?" + urlencode(dict(timeout=6000, url=TEST))
    allowed = (
        (
            method == "GET"
            and not closing
            and payload is None
            and (
                endpoint in ("/connections", "/configs", "/proxies")
                or re.fullmatch(r"/proxies/[^/?#]+", endpoint)
                or (
                    endpoint.endswith("/delay" + delay)
                    and re.fullmatch(
                        r"/(proxies|group)/[^/?#]+/delay", endpoint.split("?")[0]
                    )
                )
            )
        )
        or (
            closing
            and method == "GET"
            and re.fullmatch(r"/connections/[0-9a-fA-F-]{1,36}", endpoint)
        )
        or (
            method == "PUT"
            and not closing
            and endpoint in relay_paths
            and isinstance(payload, dict)
            and set(payload) == {"name"}
            and isinstance(payload["name"], str)
        )
        or (
            method == "PATCH"
            and not closing
            and endpoint == "/configs"
            and payload == {"mode": "rule"}
        )
    )
    if not allowed:
        raise ValueError("控制器请求超出允许范围。")
    port, key = control_info(home)
    if not port:
        raise ValueError("本机控制器未开启。")
    if not key:
        raise ValueError("控制器缺少密钥，请使用接入设置。")
    c = http.client.HTTPConnection(
        "127.0.0.1", port, timeout=30 if "/delay?" in endpoint else 2.5
    )
    try:
        c.connect()
        if port_app(port).casefold() != "flclashcore.exe":
            raise ValueError("控制器端口不属于 FlClash，已停止。")
        c.request(
            "DELETE" if closing else method,
            endpoint,
            body=json.dumps(payload).encode() if payload else None,
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + key,
            },
        )
        r = c.getresponse()
        if method in ("PUT", "PATCH") and r.status == 204:
            return True
        if closing:
            if r.status not in (200, 204, 404):
                raise ValueError("内核拒绝断开连接。")
            return r.status != 404
        if r.status != 200:
            raise ValueError("本地控制器鉴权或读取失败。")
        data = r.read(12 * 1024 * 1024 + 1)
        if len(data) > 12 * 1024 * 1024:
            raise ValueError("本次数据过大。请稍后再试。")
        if method in ("PUT", "PATCH") and not data.strip():
            return True
        return json.loads(data)
    except OSError:
        raise ValueError("控制器暂时不可用，请确认 FlClash 正在运行。") from None
    finally:
        c.close()


class Meter:
    def __init__(self):
        self.prev = {}
        self.at = None
        self.totals = None

    def change(self, doc, t):
        elapsed = t - self.at if self.at is not None else 0
        good = 0 < elapsed < 5
        rates = {}
        now = {}
        for c in doc.get("connections") or []:
            k = c.get("id")
            if not k:
                continue
            val = (int(c.get("upload", 0)), int(c.get("download", 0)))
            now[k] = val
            old = self.prev.get(k)
            if good and old is not None:
                rates[k] = tuple(max(0, n - o) / elapsed for n, o in zip(val, old))
        counts = tuple(int(doc.get(k, 0)) for k in ("uploadTotal", "downloadTotal"))
        total = (
            tuple(max(0, n - o) / elapsed for n, o in zip(counts, self.totals))
            if good and self.totals
            else None
        )
        self.at = t
        self.prev = now
        self.totals = counts
        return rates, total

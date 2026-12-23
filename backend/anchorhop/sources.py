"""Read only subscription inputs. Never expose credentials to list models."""

import http.client as http
import json
import socket
import sqlite3
import ssl
from datetime import datetime
from pathlib import Path
from urllib import error, parse, request

from .rules import LIMIT, FetchProblem, Problem, https, parse_sub


class CrossHost(FetchProblem):
    def __init__(self, src, dst):
        self.pair = (src, dst)
        super().__init__(f"订阅跳转：{src} → {dst}。确认向目标发送请求？")


class Redirect(request.HTTPRedirectHandler):
    def __init__(self, approved=False):
        self.approved = approved

    def redirect_request(self, r, fp, code, msg, headers, newurl):
        if not https(newurl):
            raise FetchProblem("拒绝不安全的跳转")
        a, b = [parse.urlsplit(u).netloc.lower() for u in (r.full_url, newurl)]
        if a != b:
            if self.approved not in (True, (a, b)):
                raise CrossHost(a, b)
            self.approved = False
            return request.Request(
                newurl,
                headers={"User-Agent": "clash.meta", "Accept-Encoding": "identity"},
            )
        return super().redirect_request(r, fp, code, msg, headers, newurl)


def classify(exc):
    if isinstance(exc, error.HTTPError):
        n = exc.code
        return f"HTTP {n} · " + (
            "授权失败，请检查订阅有效期"
            if n in (401, 403)
            else "请求过多，请稍后重试"
            if n == 429
            else "服务端异常"
            if n >= 500
            else "请求被拒绝"
        )
    e = getattr(exc, "reason", exc)
    for typ, msg in [
        (ssl.SSLCertVerificationError, "证书验证失败，请检查系统时间"),
        (ssl.SSLEOFError, "TLS 握手或传输提前中断"),
        (ssl.SSLError, "TLS 安全连接失败"),
        (socket.gaierror, "DNS 解析失败"),
        (ConnectionRefusedError, "连接被拒绝，请检查服务或代理端口"),
        (http.IncompleteRead, "响应不完整"),
        (http.RemoteDisconnected, "远端提前断开"),
        (ConnectionResetError, "连接被重置"),
        (TimeoutError, "请求超时"),
    ]:
        if isinstance(e, typ):
            return msg
    return "网络请求失败，请核对获取通道"


def parse_userinfo_header(raw):
    if not isinstance(raw, str) or not raw.strip():
        return None
    out = {}
    for part in raw.split(";"):
        k, sep, v = part.strip().partition("=")
        k = k.strip().lower()
        v = v.strip()
        if sep and k in ("upload", "download", "total", "expire") and v.isdecimal():
            out[k] = int(v)
    return out or None


def format_userinfo(info):
    if not isinstance(info, dict):
        return ""
    parts = []
    for k in ("upload", "download", "total", "expire"):
        v = info.get(k)
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            parts.append(f"{k}={v}")
    return "; ".join(parts)


def userinfo_summary(info):
    if not isinstance(info, dict):
        return ""
    total = info.get("total")
    used = (info.get("upload") or 0) + (info.get("download") or 0)
    expire = info.get("expire")
    bits = []
    if isinstance(total, int) and total > 0:
        gb = 1024**3
        bits.append(f"已用 {used / gb:.1f} GB / {total / gb:.1f} GB")
    if isinstance(expire, int) and expire > 0:
        try:
            bits.append("到期 " + datetime.fromtimestamp(expire).strftime("%Y-%m-%d"))
        except (OSError, OverflowError, ValueError):
            pass
    return " · ".join(bits)


def subscription_info(home, ident):
    if type(ident) != int or ident < 0:
        return None
    db = home / "database.sqlite"
    if not db.is_file():
        return None
    try:
        con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.2)
        try:
            cols = {r[1] for r in con.execute("PRAGMA table_info(profiles)")}
            if "subscription_info" not in cols:
                return None
            row = con.execute(
                "SELECT subscription_info FROM profiles WHERE id=?", (ident,)
            ).fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    if not row or not row[0]:
        return None
    try:
        data = json.loads(row[0])
    except (ValueError, TypeError):
        return parse_userinfo_header(str(row[0]))
    if not isinstance(data, dict):
        return None
    clean = {
        k: int(data[k])
        for k in ("upload", "download", "total", "expire")
        if isinstance(data.get(k), (int, float))
        and not isinstance(data.get(k), bool)
        and data[k] >= 0
    }
    return clean or None


def download_with_userinfo(
    url, channel="auto", proxy_port=None, allow_cross_host=False
):
    from .core import port_app

    if not https(url):
        raise FetchProblem("需要有效的 HTTPS 链接")
    handlers = [Redirect(allow_cross_host)]
    if channel == "flclash":
        if (
            type(proxy_port) != int
            or not 0 < proxy_port < 65536
            or (port_app(proxy_port) or "").casefold() != "flclashcore.exe"
        ):
            raise FetchProblem("代理端口未核验，请检查 FlClash")
        handlers.append(request.ProxyHandler({}))
    elif channel == "direct":
        handlers.append(request.ProxyHandler({}))
    elif channel not in ("system", "auto"):
        raise FetchProblem("未知获取方式")
    if channel == "flclash":

        class Tunnel(request.HTTPSHandler):
            def https_open(self, req):
                if (port_app(proxy_port) or "").lower() != "flclashcore.exe":
                    raise FetchProblem("代理端口归属变化")
                req.set_proxy(f"127.0.0.1:{proxy_port}", "http")
                return super().https_open(req)

        handlers.append(Tunnel())
    try:
        req = request.Request(
            url, headers={"User-Agent": "clash.meta", "Accept-Encoding": "identity"}
        )
        with request.build_opener(*handlers).open(req, timeout=20) as r:
            data = r.read(LIMIT + 1)
            if len(data) > LIMIT:
                raise FetchProblem("订阅超过 8 MB")
            if (
                r.headers.get("Content-Length")
                and str(len(data)) != r.headers["Content-Length"]
            ):
                raise FetchProblem("响应不完整")
            hdr_info = parse_userinfo_header(
                r.headers.get("Subscription-Userinfo")
                or r.headers.get("subscription-userinfo")
                or ""
            )
        text = data.decode("utf-8-sig").strip()
        if text.startswith("<"):
            raise FetchProblem("收到 HTML 网页，请检查链接")
        if not text:
            raise FetchProblem("节点为空")
        return text, hdr_info
    except (error.URLError, OSError, http.HTTPException, ValueError) as exc:
        raise FetchProblem(classify(exc)) from None


def download(url, channel="auto", proxy_port=None, allow_cross_host=False):
    return download_with_userinfo(url, channel, proxy_port, allow_cross_host)[0]


def read(path):
    p = Path(path)
    try:
        if p.stat().st_size > LIMIT:
            raise Problem("文件超过 8 MB")
        with p.open("rb") as f:
            raw = f.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise Problem("文件过大")
        obj = parse_sub(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError, RecursionError):
        raise Problem("文件不可读取或格式异常") from None
    if not obj:
        raise Problem("请提供含节点列表的 YAML")
    if generated(obj):
        raise Problem("不能嵌套已生成的出口配置")
    return obj, datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M")


def generated(obj):
    return obj.get("x-anchorhop", {}).get("kind") in ("combined", "standalone") or any(
        str(n).startswith("AnchorHop-") for n in obj.get("rule-providers", {})
    )


def profile(home, ident):
    if type(ident) != int or ident < 0:
        raise Problem("无效配置编号")
    p = home / "profiles" / f"{ident}.yaml"
    if p.resolve() != p:
        raise Problem("配置路径异常")
    return read(p)


def catalog(home):
    db = home / "database.sqlite"
    if not db.is_file():
        return []
    try:
        con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.2)
        try:
            rows = con.execute("SELECT id,label,type FROM profiles").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        raise Problem("本机配置库忙或版本不兼容，请稍后重试或选择本地文件") from None
    out = []
    for ident, title, kind in rows:
        if str(kind).lower() not in ("url", "custom", "0", "1"):
            continue
        try:
            obj, stamp = profile(home, ident)
        except (Problem, OSError, TypeError, AttributeError):
            continue
        name = str(title or "本机订阅")
        if any(k in name for k in ("://", "?", "@", "/", "\\")):
            name = "本机订阅"
        out.append((ident, name[:60], len(obj["proxies"]), stamp))
    return out

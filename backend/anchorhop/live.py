import base64
import ctypes as ct
import hashlib
import ipaddress
import json
import os
import re
import secrets
import sqlite3
from ctypes import wintypes as wt
from pathlib import Path
from urllib import parse

import yaml

from .core import BASE
from .rules import FIVE, LIMIT, RELAY_GROUP, STATIC_NAME, Problem, https, profile_names

HOME = Path(os.environ["APPDATA"]) / "com.follow" / "clash"
PREF = BASE / "overrides-v2.json"
WAYS = {
    "DIRECT": "直接连接",
    "STATIC": "静态代理",
    "RELAY": "普通订阅",
    "STATIC_ONLY": "独立静态出口",
}
DEST = {"DIRECT": "DIRECT", "STATIC": STATIC_NAME, "RELAY": RELAY_GROUP}


def active_names(obj=None):
    if obj is not None:
        return profile_names(obj)
    info = source_info()
    if info:
        try:
            return profile_names(profile_data(info[0]))
        except Exception:
            pass
    return profile_names(None)


def dest_map(obj=None):
    names = active_names(obj)
    roles = (obj or {}).get("x-anchorhop", {}).get("roles", {})
    return {
        "DIRECT": "DIRECT",
        "STATIC": roles.get("static_chain", names["static"]),
        "RELAY": roles.get("subscription_selector", names["relay"]),
        "STATIC_ONLY": roles.get("static_only", ""),
    }


KINDS = {
    "DOMAIN": "仅此域名",
    "DOMAIN-SUFFIX": "含子域名",
    "IP-CIDR": "IP 地址",
    "PROCESS-NAME": "软件",
    "PAIR": "软件 + 域名",
}
# Keep provider names fixed across upgrades. Concord assigns each provider an isolated cache file.
BINS = [
    ("pair", ("PAIR",)),
    ("exact", ("DOMAIN", "IP-CIDR")),
    ("suffix", ("DOMAIN-SUFFIX",)),
    ("app", ("PROCESS-NAME",)),
]
SETS = [(f"AnchorHop-{tag}-{way}", types, way) for tag, types in BINS for way in WAYS]


def domain(raw, sub=False):
    s = raw.strip()
    if not s or any(ord(c) < 32 for c in s):
        raise Problem("请粘贴可用的网址或域名。")
    try:
        u = parse.urlsplit(s if "://" in s else "https://" + s.removeprefix("//"))
        if (
            u.scheme not in ("http", "https")
            or not u.hostname
            or u.username is not None
        ):
            raise ValueError()
        _ = u.port
        host = u.hostname.lower().rstrip(".").encode("idna").decode("ascii")
    except Exception:
        raise Problem("仅支持 HTTP、HTTPS 网址或域名，不能带登录凭据。")
    try:
        ip = ipaddress.ip_address(host)
        if ip.version != 4:
            raise Problem("当前仅接受域名或 IPv4。")
        return "IP-CIDR", str(ip) + "/32"
    except ValueError:
        pass
    if (
        len(host) > 253
        or re.fullmatch(r"[\d.]+", host)
        or "." not in host
        or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
            for x in host.split(".")
        )
    ):
        raise Problem("格式不对，请粘贴完整网址或域名。")
    return ("DOMAIN-SUFFIX" if sub else "DOMAIN"), host


def proc_name(s):
    s = s.strip()
    if len(s) > 250 or not re.fullmatch(
        r'[^,\\/:*?"<>|\x00-\x1f()]+\.exe', s, re.IGNORECASE
    ):
        raise Problem("请选择进程或填写完整的程序名称，例如 chrome.exe。")
    return s


def apps():
    class E(ct.Structure):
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

    k = ct.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = wt.HANDLE
    h = k.CreateToolhelp32Snapshot(2, 0)
    if h == wt.HANDLE(-1).value:
        raise Problem("进程列表打开失败。可手填进程名。")
    lst = {}
    try:
        e = E()
        e.size = ct.sizeof(e)
        ok = k.Process32FirstW(wt.HANDLE(h), ct.byref(e))
        while ok:
            if e.name.lower().endswith(".exe"):
                lst[e.name] = lst.get(e.name, 0) + 1
            ok = k.Process32NextW(wt.HANDLE(h), ct.byref(e))
    finally:
        k.CloseHandle(wt.HANDLE(h))
    return sorted(lst.items(), key=lambda kv: kv[0].casefold())


def check_rows(rows):
    if not isinstance(rows, list) or len(rows) > 3000:
        raise Problem("规则数过多")
    used = set()
    for row in rows:
        if (
            not isinstance(row, list)
            or len(row) != 3
            or not all(isinstance(i, str) for i in row)
        ):
            raise Problem("规则结构不正确。")
        kind, v, way = row
        if kind not in KINDS or way not in WAYS:
            raise Problem("分流设置有误。")
        if kind == "PAIR":
            app, _, host = v.partition("|")
            if proc_name(app) != app or domain(host) != ("DOMAIN", host):
                raise Problem("组合规则需要具体域名和软件。")
        elif kind == "PROCESS-NAME" and proc_name(v) != v:
            raise Problem("进程格式错误")
        if kind in ("PROCESS-NAME", "PAIR"):
            pass
        elif kind == "IP-CIDR":
            if str(ipaddress.IPv4Network(v)) != v or not v.endswith("/32"):
                raise Problem("IP 格式不正确。")
        elif domain(v, kind == "DOMAIN-SUFFIX") != (kind, v):
            raise Problem("域名格式不正确。")
        if (kind, v.lower()) in used:
            raise Problem("有重复规则，请检查。")
        used.add((kind, v.lower()))
        if kind == "DOMAIN-SUFFIX":
            for a, b, c in rows:
                if a == kind and c != way and v.endswith("." + b):
                    raise Problem(
                        "两个包含子域名的范围冲突。请把更具体的那条改成仅此域名。"
                    )
    return rows


def payload(rows, kinds, way):
    lines = []
    for k, v, w in rows:
        if w != way or k not in kinds:
            continue
        if k == "PAIR":
            app, h = v.split("|")
            lines.append(f"AND,((PROCESS-NAME,{app}),(DOMAIN,{h}))")
        else:
            lines.append(k + "," + v)
    return lines or ["DOMAIN,anchorhop-empty-set.invalid"]


def context():
    info = source_info()
    if not info:
        return ("draft", "draft", "")
    p, _ = info
    if p.stat().st_size > LIMIT:
        raise Problem("配置过大")
    raw = p.read_bytes()
    try:
        obj = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise Problem("配置解析失败") from None
    if not isinstance(obj, dict) or not isinstance(obj.get("x-anchorhop", {}), dict):
        raise Problem("配置格式异常")
    meta = obj.get("x-anchorhop", {})
    kind = meta.get("kind", "original")
    if kind == "combined" and not linked(obj):
        raise Problem("组合配置不完整")
    if kind == "original" and not meta and linked(obj):
        kind = "legacy"
    return (kind, p.stem, hashlib.sha256(raw).hexdigest())


def storage(ctx=None):
    kind, ident, _ = ctx or context()
    if kind == "draft":
        return PREF
    return BASE / "profiles" / ident / "rules.json"


def readrows():
    ctx = context()
    if ctx[0] in ("original", "standalone"):
        return []
    path = storage(ctx)
    if not path.exists() and ctx[0] == "legacy":
        path = PREF
    if path.exists():
        return check_rows(json.loads(path.read_text("utf8")))
    if ctx[0] == "combined":
        obj = profile_data(source_info()[0])
        return check_rows(obj["x-anchorhop"].get("rows", []))
    return []


def atomic(path, blob):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_bytes() == blob:
        return
    tmp = path.with_name(path.name + "." + secrets.token_hex(6) + ".tmp")
    try:
        with tmp.open("xb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_rows(rows, expected=None):
    check_rows(rows)
    ctx = context()
    if expected is not None and expected != ctx:
        raise Problem("配置已切换或更新，请重新加载")
    if ctx[0] not in ("combined", "legacy", "draft"):
        raise Problem("当前配置只读，不注入规则")
    if ctx[0] == "legacy" and any(w == "STATIC_ONLY" for _, _, w in rows):
        raise Problem("请先生成新版组合配置")
    path = storage(ctx)
    before = readrows()
    info = source_info()
    if context() != ctx:
        raise Problem("配置已变更")
    atomic(path.with_suffix(".previous"), json.dumps(before).encode())
    atomic(path, json.dumps(rows, ensure_ascii=False).encode())
    try:
        if context() != ctx or (info and not sync(rows, info, ctx)):
            raise Problem("规则未同步，配置发生变化")
    except Exception:
        atomic(path, json.dumps(before).encode())
        raise


def source_info():
    try:
        a = json.loads((HOME / "accepted.json").read_text("utf-8-sig"))
        if a["outcome"] != "accepted":
            return None
        recipe = a["recipe"]
        p = Path(recipe["source"]["path"]).resolve()
        if (
            not p.is_absolute()
            or p.parent
            not in (
                (HOME / "profiles").resolve(),
                (HOME / "profiles/sources").resolve(),
            )
            or not p.stem.isdecimal()
            or p.suffix != ".yaml"
        ):
            return None
        mode = next(
            (
                i.get("value")
                for i in reversed(recipe.get("patch", []))
                if i.get("path") == "/mode"
            ),
            "rule",
        )
        mode = a.get("settings", {}).get("general", {}).get("mode", mode)
        return p, mode
    except Exception:
        return None


def profile_data(p):
    if p.stat().st_size > LIMIT:
        raise Problem("配置超过 8 MB。")
    obj = yaml.safe_load(p.read_text("utf-8-sig"))
    if not isinstance(obj, dict):
        raise Problem("未能识别该配置。")
    return obj


OLD_SETS = [x for x in SETS if x[2] != "STATIC_ONLY"]


def bins(obj):
    return SETS if obj.get("x-anchorhop", {}).get("kind") == "combined" else OLD_SETS


def linked(obj):
    sets = obj.get("rule-providers", {})
    dest = dest_map(obj)
    return all(
        sets.get(n, {}).get("type") in ("inline", "file")
        and "RULE-SET," + n + "," + dest[w] in obj.get("rules", [])
        for n, k, w in bins(obj)
    )


def attach(obj, rows):
    check_rows(rows)
    names = active_names(obj)
    dest = dest_map(obj)
    is_modern = "x-anchorhop" in obj
    if is_modern:
        obj["x-anchorhop"]["rows"] = rows
    if not any(g.get("name") == names["relay"] for g in obj.get("proxy-groups", [])):
        raise Problem(f"未找到中转策略组（{names['relay']}）。")
    if dest["STATIC"] not in [
        p.get("name") for p in obj.get("proxies", []) + obj.get("proxy-groups", [])
    ]:
        raise Problem(f"未找到固定出口（{names['static']}）。请用链式配置页生成配置。")
    providers = obj.setdefault("rule-providers", {})
    if any(n in providers for n, k, w in SETS) and not linked(obj):
        raise Problem("已有同名规则集，未修改。")
    rules = [
        s
        for s in obj["rules"]
        if not s.startswith(("RULE-SET,AnchorHopV1-", "RULE-SET,AnchorHop-"))
        and s not in FIVE[:2]
    ]
    prefix = []
    for n, k, w in bins(obj):
        if is_modern:
            providers[n] = {
                "type": "inline",
                "behavior": "classical",
                "payload": payload(rows, k, w),
            }
        else:
            providers[n] = {
                "type": "file",
                "path": "./AnchorHop/" + n + ".yaml",
                "behavior": "classical",
                "format": "yaml",
            }
        prefix.append("RULE-SET," + n + "," + dest[w])
    rules = FIVE[:2] + rules
    pos = 0
    while pos < len(rules) and rules[pos] in FIVE[:2]:
        pos += 1
    obj["rules"] = rules[:pos] + prefix + rules[pos:]
    return "# AnchorHop-5 live\n" + yaml.safe_dump(
        obj, allow_unicode=True, sort_keys=False, width=4096
    )


def clone_current(rows):
    info = source_info()
    if not info:
        raise Problem("请先启动 FlClash 并选中静态 IP 配置，或从链式配置页新建。")
    p, mode = info
    obj = profile_data(p)
    if linked(obj):
        raise Problem("已接入，直接点保存即可。")
    names = active_names(obj)
    if names["static"] not in [
        v.get("name") for v in obj.get("proxies", []) + obj.get("proxy-groups", [])
    ]:
        raise Problem("未识别当前静态出口配置。请切到旧配置或用一键配置页生成。")
    # A copied custom profile cannot refer to another profile by its private path.
    # Resolve only the named airport references in this user's current profile.
    for n, v in obj.get("proxy-providers", {}).items():
        if v.get("type") != "file":
            continue
        path = Path(v["path"]).resolve()
        if path.parent != (HOME / "profiles").resolve() or not path.stem.isdecimal():
            raise Problem("不支持独立文件型订阅来源，请改用一键配置页的订阅链接。")
        db = sqlite3.connect(
            (HOME / "database.sqlite").as_uri() + "?mode=ro", uri=True, timeout=2
        )
        try:
            r = db.execute(
                "select url from profiles where id=? and label=?", (int(path.stem), n)
            ).fetchone()
        finally:
            db.close()
        if not r or not https(r[0]):
            raise Problem("找不到对应的 HTTPS 订阅，请从一键配置页生成。")
        v.pop("path")
        v.update(
            type="http", url=r[0], interval=86400, header={"User-Agent": ["clash.meta"]}
        )
        v.setdefault("exclude-filter", "订阅|官网|剩余|流量|到期|超时")
    if any(v.get("type") == "file" for v in obj.get("rule-providers", {}).values()):
        raise Problem("旧配置引用了额外的本地文件，请用一键配置页生成。")
    return attach(obj, rows)


def sync(rows, info, expected=None):
    p, mode = info
    if (
        p.resolve() != p
        or p.parent
        not in ((HOME / "profiles").resolve(), (HOME / "profiles/sources").resolve())
        or not p.stem.isdecimal()
        or p.suffix != ".yaml"
        or not linked(profile_data(p))
    ):
        return False
    check_rows(rows)
    obj = profile_data(p)
    providers = obj.get("rule-providers") or {}
    if any(
        providers.get(n, {}).get("type") == "inline"
        for n, _, _ in bins(obj)
    ):
        old_blob = p.read_bytes()
        if "x-anchorhop" in obj:
            obj["x-anchorhop"]["rows"] = rows
        for n, k, w in bins(obj):
            providers[n] = {
                "type": "inline",
                "behavior": "classical",
                "payload": payload(rows, k, w),
            }
        new_blob = (
            "# AnchorHop-5 live\n"
            + yaml.safe_dump(obj, allow_unicode=True, sort_keys=False, width=4096)
        ).encode("utf8")
        if len(new_blob) > LIMIT:
            raise Problem("配置超过 8 MB。")
        if new_blob == old_blob:
            return True
        backup = BASE / "rule-backup" / (p.stem + ".yaml")
        atomic(backup, old_blob)
        try:
            if expected and context() != expected:
                raise Problem("配置已变化")
            atomic(p, new_blob)
            if p.read_bytes() != new_blob:
                raise OSError()
        except Exception:
            try:
                atomic(p, old_blob)
            except OSError:
                raise Problem("回滚不完整，请检查规则备份。")
            raise Problem("写入失败，已回滚")
        return True
    root = HOME / "profiles/providers" / p.stem / "rules"
    if not root.resolve().is_relative_to((HOME / "profiles/providers").resolve()):
        raise Problem("规则目录异常。")
    files = {}
    for n, k, w in bins(obj):
        # Official Concord confine_providers mapping for local file resources.
        cache = hashlib.md5(
            ("rule-providers/" + n).encode(), usedforsecurity=False
        ).hexdigest()
        body = yaml.safe_dump(
            {"payload": payload(rows, k, w)}, allow_unicode=True
        ).encode("utf8")
        if yaml.safe_load(body)["payload"] != payload(rows, k, w):
            raise Problem("校验失败")
        files[root / cache] = body
    version = root / "anchorhop-v2.json"
    digest = hashlib.sha256(b"".join(files.values())).hexdigest()
    files[version] = json.dumps({"schema": 2, "revision": digest}).encode()
    if any(f.resolve() != f for f in files):
        raise Problem("规则目录包含重定向路径。")
    old = {f: f.read_bytes() if f.exists() else None for f in files}
    if all(old[f] == b for f, b in files.items()):
        return True
    snapshot = BASE / "rule-backup" / (p.stem + ".json")
    atomic(
        snapshot,
        json.dumps(
            {
                f.name: base64.b64encode(b).decode() if b is not None else None
                for f, b in old.items()
            }
        ).encode(),
    )
    changed = []
    try:
        for f, b in files.items():
            if expected and context() != expected:
                raise Problem("配置已变化")
            if old[f] != b:
                atomic(f, b)
                changed.append(f)
        if any(f.read_bytes() != b for f, b in files.items()):
            raise OSError()
    except Exception:
        failed = []
        for f in reversed(changed):
            try:
                if old[f] is None:
                    f.unlink(missing_ok=True)
                else:
                    atomic(f, old[f])
                if (f.read_bytes() if f.exists() else None) != old[f]:
                    failed.append(f.name)
            except OSError:
                failed.append(f.name)
        if failed:
            raise Problem("回滚不完整，请检查规则备份。")
        raise Problem("写入失败，已回滚")
    return True


def metadata():
    info = source_info()
    if not info:
        return {}
    obj = profile_data(info[0])
    meta = obj.get("x-anchorhop")
    if meta and meta.get("kind") in ("combined", "standalone"):
        return meta
    if linked(obj):
        return {"kind": "legacy", "names": profile_names(obj)}
    return {
        "kind": "original",
        "nodes": [
            p["name"]
            for p in obj.get("proxies", [])
            if isinstance(p, dict) and "name" in p
        ],
    }


def candidate_exit(obj=None):
    if obj is None:
        info = source_info()
        if not info:
            return ""
        try:
            obj = profile_data(info[0])
        except Exception:
            return ""
    if not isinstance(obj, dict):
        return ""
    meta = obj.get("x-anchorhop") or {}
    if isinstance(meta, dict):
        srv = str(meta.get("static_server") or "").strip()
        if srv:
            try:
                return str(ipaddress.IPv4Address(srv))
            except ValueError:
                pass
    proxies = [p for p in (obj.get("proxies") or []) if isinstance(p, dict)]
    preferred = [
        p for p in proxies if p.get("dialer-proxy") and p.get("type") in ("socks5", "http")
    ] + [p for p in proxies if p.get("type") in ("socks5", "http")]
    for p in preferred:
        srv = str(p.get("server") or "").strip()
        if srv:
            try:
                return str(ipaddress.IPv4Address(srv))
            except ValueError:
                continue
    return ""

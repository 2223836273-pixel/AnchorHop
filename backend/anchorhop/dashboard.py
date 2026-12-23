import re
import sqlite3
from collections import defaultdict
from datetime import datetime

from .control import control_info, read_api
from .live import HOME, active_names, domain
from .rules import RELAY_GROUP, STATIC_NAME

FIXED = {STATIC_NAME}
LABEL = {
    "R": "订阅来源代理",
    "D": "直连",
    "J": "静态代理",
    "M": "多种线路",
    "P": "其他代理",
    "?": "待确认",
    "X": "已拦截",
}


def route(node, direct=None, names=None):
    nodes = [node] if isinstance(node, str) else list(node or [])
    if direct or (direct is None and nodes and nodes[0] == "DIRECT"):
        return "D"
    if any(x in ("REJECT", "REJECT-DROP") for x in nodes):
        return "X"
    nset = names or active_names()
    if "kind" in nset:
        roles = nset.get("roles", {})
        for key, tag in [
            ("static_chain", "J"),
            ("static_only", "S"),
            ("subscription_selector", "R"),
            ("relay_selector", "R"),
        ]:
            if roles.get(key) and roles[key] in nodes:
                return tag
        if nset["kind"] == "original" and any(
            n in nodes for n in nset.get("nodes", [])
        ):
            return "R"
        if nset["kind"] != "legacy":
            return "?"
        nset = nset["names"]
    fixed_set = FIXED | {nset["static"]}
    relay_set = {RELAY_GROUP, nset["relay"]}
    if any(x in fixed_set for x in nodes):
        return "J"
    if any(x in relay_set for x in nodes):
        return "R"
    if nodes and nodes[0] and nodes[0] != "DIRECT":
        return "P"
    return "?"


def clean(x):
    return re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", "", str(x or ""))[:350]


def history(home=HOME):
    db = sqlite3.connect(
        (home / "usage.sqlite").as_uri() + "?mode=ro", uri=True, timeout=0.3
    )
    try:
        db.execute("pragma query_only=ON")
        day = int(datetime.now().strftime("%Y%m%d"))
        rows = db.execute(
            "select host,app,node,direct,up+down,domain from usage_records where day=? and up+down>0",
            (day,),
        )
        return [
            (
                clean(h or dm).lower().rstrip(".") or "未知地址",
                clean(a).split("\\")[-1] or "未识别进程",
                route(n, bool(d)),
                clean(n),
                int(size),
                "",
                clean(dm).lower().rstrip("."),
            )
            for h, a, n, d, size, dm in rows
        ]
    finally:
        db.close()


def controller(home=HOME):
    return control_info(home)[1] or None


def from_live(doc, rates=None, names=None):
    out = []
    nset = names or active_names()
    for x in doc.get("connections") or []:
        m = x.get("metadata") or {}
        chain = x.get("chains") or []
        host = (
            clean(m.get("host") or m.get("sniffHost") or m.get("destinationIP"))
            .lower()
            .rstrip(".")
            or "未知地址"
        )
        app = (
            clean(m.get("process") or m.get("processPath"))
            .replace("\\", "/")
            .split("/")[-1]
            or "未识别进程"
        )
        name = clean(" ← ".join(chain))
        rule = clean(x.get("rule")) + " " + clean(x.get("rulePayload"))
        out.append(
            (
                host,
                app,
                route(chain, names=nset),
                name,
                int(x.get("upload") or 0) + int(x.get("download") or 0),
                rule.strip(),
                "",
                int(x.get("upload", 0)),
                int(x.get("download", 0)),
                (rates or {}).get(x.get("id")),
            )
        )
    return out


def live(home=HOME):
    return from_live(read_api("/connections", home))


def delta(rows, base):
    return [
        (*r[:4], r[4] - base.get(r[:4], 0), *r[5:])
        for r in rows
        if r[4] > base.get(r[:4], 0)
    ]


def query(s):
    s = s.strip().casefold()
    if not s:
        return ""
    if "://" in s or "/" in s or "?" in s or "." in s:
        try:
            return domain(s)[1].removesuffix("/32")
        except Exception:
            pass
    return s


def group(rows, by, q="", lib=None):
    data = defaultdict(list)
    needle = query(q)
    for row in rows:
        if needle and not any(needle in x.casefold() for x in row[:2]):
            if not lib or not any(
                needle in lib.name(x, i == 1).casefold() for i, x in enumerate(row[:2])
            ):
                continue
        key = (row[6] if len(row) > 6 and row[6] else row[0]) if by == 2 else row[by]
        data[key].append(row)
    groups = []
    for key, val in data.items():
        val.sort(key=lambda r: -r[4])
        tags = {r[2] for r in val}
        peers = list(dict.fromkeys(r[0 if by == 1 else 1] for r in val))
        tag = next(iter(tags)) if len(tags) == 1 else "M"
        groups.append((key, tag, peers, sum(r[4] for r in val), val))
    return sorted(
        groups, key=lambda g: (g[0].casefold() != needle, -g[3], g[0].lower())
    )


def size(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%d" % n if unit == "B" else "%.1f" % n) + " " + unit
        n /= 1024

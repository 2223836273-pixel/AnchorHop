import hashlib
import json
import re
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .core import conn, public
from .live import check_rows, proc_name
from .rules import (
    LIMIT,
    Problem,
    build,
    build_standalone,
    normalize_names,
    normalize_scenes,
)

MAGIC = b"ANCHORHOP1\x01"


def smart(text, protocol="socks5"):
    s = text.strip()
    m = re.match("^(http|socks5)://", s, re.I)
    if m:
        return m[1].lower(), conn(s[m.end() :])
    labels = {
        "host": "主机/IP 主机 服务器 地址 IP地址 IP Host Server IPv4",
        "port": "端口 Port",
        "user": "账号 帐号 用户名 User Username",
        "password": "密码 Password Pass",
        "type": "协议 类型 Protocol Type",
    }
    keys = {
        key.casefold(): field
        for field, names in labels.items()
        for key in names.split()
    }
    fields = {}
    for line in s.splitlines():
        a = re.fullmatch(r"\s*([^:：=]+?)\s*[:：=]\s*(.+)", line)
        if a and a[1].casefold() in keys:
            if keys[a[1].casefold()] in fields:
                raise ValueError("重复字段")
            fields[keys[a[1].casefold()]] = a[2].strip()
    if fields:
        modes = re.findall(
            r"(?<![a-z0-9])(socks\s*5|http)(?![a-z0-9])",
            fields.get("type", protocol),
            re.I,
        )
        if len(modes) != 1:
            raise ValueError()
        protocol = re.sub(r"\s+", "", modes[0]).lower()
        if not {"host", "port", "user", "password"} <= fields.keys():
            raise ValueError("字段不完整")
        s = ":".join(fields[x] for x in ("host", "port", "user", "password"))
    return protocol, conn(s)


def validate(data):
    base_keys = {"account", "rules", "options", "sites", "aliases", "preset"}
    optional_keys = {"names", "scenes", "enable_scenes", "quic_reject"}
    if not (base_keys <= set(data) <= (base_keys | optional_keys)):
        raise ValueError()
    if len(data["options"]) != 4 or not all(
        isinstance(x, str) for x in data["account"]
    ):
        raise ValueError()
    if any(
        re.search(r"(?i)([a-z]:[\\/]|^\\\\|https?://)", s) for s in data["options"][2:]
    ):
        raise Problem("过滤词和固定节点名不能包含文件路径或网址。")
    names = normalize_names(data["names"]) if "names" in data else None
    if "scenes" in data:
        normalize_scenes(data["scenes"])
    for flag in ("enable_scenes", "quic_reject"):
        if flag in data and not isinstance(data[flag], bool):
            raise ValueError()
    if len(data["account"]) != 5:
        raise ValueError()
    if data["account"][0]:
        build(data["account"], None, *data["options"], names=names)
    else:
        if data["options"][1] not in (0, 1, 2):
            raise ValueError()
        build_standalone(data["account"], data["options"][0], names)

    check_rows(data["rules"])
    if data["preset"] not in (0, 1) or len(data["sites"]) != 2:
        raise ValueError()
    for s in data["sites"]:
        public(s)
    for k, v in data["aliases"].items():
        proc_name(k)
        if not isinstance(v, str) or len(v) > 180 or re.search(r"[\\/:|\x00-\x1f]", v):
            raise ValueError()
    return data


def cipher(password, salt):
    return AESGCM(hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 650000, 32))


def seal(data, password):
    if len(password) < 10:
        raise Problem("口令至少 10 位。")
    s = secrets.token_bytes(16)
    n = secrets.token_bytes(12)
    raw = (
        MAGIC
        + s
        + n
        + cipher(password, s).encrypt(n, json.dumps(validate(data)).encode(), MAGIC)
    )
    if len(raw) > LIMIT:
        raise Problem("迁移包超过大小限制")
    return raw


def unseal(raw, password):
    try:
        if not raw.startswith(MAGIC) or len(raw) > LIMIT:
            raise ValueError()
        b = raw[len(MAGIC) :]
        return validate(
            json.loads(cipher(password, b[:16]).decrypt(b[16:28], b[28:], MAGIC))
        )
    except Exception:
        raise Problem("口令不正确、文件损坏或版本不支持，未导入。")


def merge(rows, new):
    return check_rows(rows + [r for r in check_rows(new) if r not in rows])

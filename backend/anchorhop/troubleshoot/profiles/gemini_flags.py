import json, os, psutil, re
from pathlib import Path
from ..transaction import Edit, safe
from ..registry import Operation
from ..models import (
    Blocked,
    Status,
    DiagnosisItem,
    RepairAction,
    DiffLine,
    VerifyResult,
)

ID = "gemini_flags"
TITLE = "Gemini 原生代理解析（实验性）"
KEY = "45927467"
ACTION = RepairAction("resolver", "启用代理解析器")


def discover():
    return Path(os.environ["APPDATA"]) / "gemini/flags"


def log():
    return Path(os.environ["LOCALAPPDATA"]) / "Gemini/connector.log"


def parse(raw):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError()
        return dict(pairs)

    return json.loads(raw, object_pairs_hook=unique)


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def targets(root):
    account = root / "active_account.json"
    paths = [root / "default.json"]
    if account.exists():
        safe(account)
        obj = parse(account.read_bytes())
        if isinstance(obj, dict):
            ids = [
                obj[k]
                for k in (
                    "accountId",
                    "activeAccountId",
                    "gaiaId",
                    "id",
                    "account_id",
                    "activeAccount",
                    "active_account",
                )
                if k in obj
            ]
            if len(ids) != 1:
                raise ValueError()
            obj = ids[0]
        if not re.fullmatch("[0-9]{1,32}", str(obj)):
            raise ValueError()
        paths.append(root / (str(obj) + ".json"))
    elif any(p.stem.isdecimal() for p in root.glob("*.json")):
        raise ValueError()
    return paths


def changes(root, freeze=False):
    edits = []
    diff = []
    try:
        for p in targets(root):
            safe(p)
            raw = p.read_bytes()
            outer = parse(raw)
            if not isinstance(outer["rawWizPayload"], str):
                raise ValueError()
            inner = parse(outer["rawWizPayload"])
            label = "default.json" if p.stem == "default" else "当前账户.json"
            for part, name in [(outer, "flags"), (inner, "rawWizPayload.flags")]:
                v = part["flags"][KEY]
                if type(v) is not bool:
                    raise ValueError()
                if not v:
                    part["flags"][KEY] = True
                    if part is inner:
                        outer["rawWizPayload"] = encode(inner)
                    diff.append(
                        DiffLine(label, 0, name + "." + KEY + " = false", "true")
                    )
            if parse(raw) != outer:
                b = encode(outer).encode()
                if parse(b) != outer or parse(outer["rawWizPayload"]) != inner:
                    raise ValueError()
                edits.append(Edit(p, raw, b, freeze))
    except (KeyError, TypeError, ValueError, OSError):
        raise Blocked("账户或开关结构不兼容，未修改") from None
    return edits, diff


def diagnose():
    root = discover()
    if not root.is_dir():
        return DiagnosisItem(ID, TITLE, Status.NA, "未安装或无配置")
    try:
        edits, _ = changes(root)
    except Blocked as e:
        return DiagnosisItem(ID, TITLE, Status.WARN, str(e))
    return DiagnosisItem(
        ID,
        TITLE,
        Status.WARN if edits else Status.OK,
        "可尝试兼容修复" if edits else "开关已开启",
        actions=[ACTION] if edits else [],
    )


def guard():
    if any(
        (p.info["name"] or "").lower() == "gemini.exe"
        for p in psutil.process_iter(["name"])
    ):
        raise Blocked("请先从托盘退出 Gemini")


def rollback_guard(key):
    guard()


def verify(offset=0):
    try:
        with log().open("rb") as f:
            f.seek(offset)
            if b"Enabling proxy resolver" in f.read():
                return VerifyResult(Status.OK, "日志已确认解析器启用，登录仍需验证")
    except OSError:
        pass
    return VerifyResult(Status.UNVERIFIED, "尚未观察到新日志，请重启 Gemini 后复查")


def plan(options):
    root = discover()
    freeze = options.get("lock_readonly") is True
    edits, diff = changes(root, freeze)
    if not edits:
        raise Blocked("无需修复")

    selected = targets(root)

    def check():
        guard()
        if (
            discover() != root
            or targets(root) != selected
            or any(e.path not in selected for e in edits)
        ):
            raise Blocked("当前账户发生变化")

    def verified():
        pending, _ = changes(root)
        if pending:
            return VerifyResult(Status.ERROR, "开关回读异常，请检查备份")
        return verify(offset)

    offset = log().stat().st_size if log().exists() else 0
    return Operation(
        ("启用并锁定只读（实验性）" if freeze else "启用代理解析")
        + " · 勿删备份，大版本升级后请复核",
        ACTION,
        diff,
        edits,
        verified,
        check,
    )

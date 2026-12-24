"""DPAPI protected write-ahead journal. Never export private records."""

import hashlib, json, stat, uuid, threading
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass
import win32crypt
from ..core import BASE
from ..live import atomic
from .models import Blocked, HistoryEntry

ROOT = BASE / "doctor-backups"
lock = threading.RLock()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def safe(p):
    if (
        not p.is_absolute()
        or p.resolve() != p
        or p.is_symlink()
        or (p.exists() and p.stat().st_nlink != 1)
    ):
        raise Blocked("路径存在重定向或硬链接，已停止")


def readonly(p):
    return not bool(p.stat().st_mode & stat.S_IWRITE)


@dataclass
class Edit:
    path: Path
    before: bytes
    after: bytes
    freeze: bool = False

    def __post_init__(self):
        safe(self.path)
        self.was_locked = readonly(self.path)


def seal(b):
    return win32crypt.CryptProtectData(b, "AnchorHop", None, None, None, 1)


def unseal(b):
    return win32crypt.CryptUnprotectData(b, None, None, None, 1)[1]


def records():
    p = ROOT / "history.json"
    safe(p)
    return json.loads(p.read_bytes()) if p.exists() else []


def save(rows):
    atomic(ROOT / "history.json", json.dumps(rows).encode())


def history():
    with lock:
        return [HistoryEntry(**r["view"]) for r in reversed(records())]


def write(p, old, new, locked):
    safe(p)
    if p.read_bytes() != old:
        raise Blocked("文件已被其他程序修改，请重新诊断")
    prev = readonly(p)
    try:
        if prev:
            p.chmod(stat.S_IWRITE)
        atomic(p, new)
        p.chmod(stat.S_IREAD if locked else stat.S_IWRITE)
        if p.read_bytes() != new or readonly(p) != locked:
            raise OSError()
    except Exception:
        if p.read_bytes() == old:
            p.chmod(stat.S_IREAD if prev else stat.S_IWRITE)
        raise


def details(r):
    return json.loads(unseal(bytes.fromhex(r["private"])))


def restore(r, undo):
    data = details(r)
    todo = []
    for f in data["files"]:
        p = Path(f["path"])
        safe(p)
        b = ROOT / f["backup"]
        safe(b)
        old = unseal(b.read_bytes())
        cur = p.read_bytes()
        if digest(old) != f["sha"]:
            raise Blocked("备份损坏")
        if cur == old and readonly(p) == f["locked"]:
            continue
        if digest(cur) != f["new"] or (
            r["view"]["state"] == "applied" and readonly(p) != f["freeze"]
        ):
            raise Blocked("发现第三方修改，未覆盖")
        todo.append((p, cur, old, f["locked"]))
    if data["effect"]:
        undo(data["effect"])
    for args in reversed(todo):
        write(*args)


def rollback(key, undo):
    with lock:
        rows = records()
        r = next((r for r in rows if r["view"]["entry_id"] == key), None)
        if not r or r["view"]["state"] == "restored":
            raise Blocked("没有可恢复的记录")
        restore(r, undo)
        r["view"]["state"] = "restored"
        save(rows)


def commit(
    item, title, edits, guard=lambda: None, effect=None, execute=None, undo=None
):
    with lock:
        guard()
        if effect and effect.get("kind") == "proxy" and effect.get("skip_if_off"):
            from .win_proxy import settings

            if not settings()["enabled"]:
                effect = None
        rows = records()
        files = []
        now = datetime.now(timezone.utc)
        key = now.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex
        for i, e in enumerate(edits):
            safe(e.path)
            if e.path.read_bytes() != e.before or readonly(e.path) != e.was_locked:
                raise Blocked("预览已失效，请重新诊断")
            b = ROOT / f"{key}-{i}.bak"
            safe(b)
            atomic(b, seal(e.before))
            if unseal(b.read_bytes()) != e.before:
                raise Blocked("备份失败，操作中止")
            files.append(
                dict(
                    path=str(e.path),
                    backup=b.name,
                    sha=digest(e.before),
                    new=digest(e.after),
                    locked=e.was_locked,
                    freeze=e.freeze,
                )
            )
        record = dict(
            view=dict(
                entry_id=key,
                item_id=item,
                timestamp=now.isoformat(),
                summary=title,
                state="pending",
            ),
            private=seal(json.dumps(dict(files=files, effect=effect)).encode()).hex(),
        )
        rows.append(record)
        save(rows)
        done = False
        try:
            for e in edits:
                guard()
                if readonly(e.path) != e.was_locked:
                    raise Blocked("属性已改变")
                write(e.path, e.before, e.after, e.freeze)
            if effect:
                execute(effect)
                done = True
            record["view"]["state"] = "applied"
            save(rows)
        except Exception:
            try:
                restore(record, undo if done else lambda _: None)
                record["view"]["state"] = "restored"
                save(rows)
            except Exception:
                raise Blocked("恢复未完成，请核对修复记录与备份") from None
            raise
        return key

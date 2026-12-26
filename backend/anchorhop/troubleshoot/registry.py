"""Explicit built-ins. Keep executable closures out of public dataclasses."""

from dataclasses import dataclass
from . import transaction as tx
from .models import VerifyResult, Status, Blocked


@dataclass
class Operation:
    summary: str
    action: object
    diffs: list
    edits: list
    verify: object
    guard: object = lambda: None
    effect: dict | None = None
    execute: object = None
    undo: object = None
    immediate: object = None


class Profile:
    def __init__(self, module):
        self.module = module
        self.discover = module.discover
        self.diagnose = module.diagnose
        self.plan = module.plan

    def verify(self, op):
        return op.verify()

    def apply(self, op):
        if op.immediate:
            op.immediate()
            return self.verify(op)
        key = tx.commit(
            self.module.ID,
            op.summary,
            op.edits,
            op.guard,
            op.effect,
            op.execute,
            op.undo,
        )
        try:
            result = self.verify(op)
        except Exception:
            result = VerifyResult(Status.UNVERIFIED, "已执行，复测未完成")
        return VerifyResult(result.status, result.summary, key, result.evidence)

    def rollback(self, key):
        if hasattr(self.module, "rollback_guard"):
            self.module.rollback_guard(key)
        tx.rollback(key, getattr(self.module, "undo", None))


def builtin():
    from . import tun
    from .profiles import (
        bg_keepalive,
        codex_env,
        conflict_procs,
        gemini_flags,
        proxy_stability,
        stale_proxy,
        tcp_ports,
        windows_store,
    )

    return {
        m.ID: Profile(m)
        for m in (
            tun,
            stale_proxy,
            codex_env,
            gemini_flags,
            windows_store,
            conflict_procs,
            proxy_stability,
            tcp_ports,
            bg_keepalive,
        )
    }


def choose(options, actions):
    key = options.get(
        "action",
        actions[0].key if len(actions) == 1 and not actions[0].requires_admin else "",
    )
    for a in actions:
        if a.key == key:
            return a
    raise Blocked("请单独选择修复操作")

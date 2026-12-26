"""Call from a worker. Preview tokens are session-local, single-use and expire."""

import secrets, time, threading
from pathlib import Path
from .registry import builtin
from .models import (
    Blocked,
    Status,
    DiagnosisReport,
    DiagnosisItem,
    RepairPlan,
    VerifyResult,
    RepairAction,
    DiffLine,
    Evidence,
)
from . import transaction as tx
from .privacy import export_report as export_report, redact

profiles = builtin()
_pending = {}
_lock = threading.RLock()
_demo = False


def run_diagnosis(demo=False):
    global _demo
    with _lock:
        _demo = demo
        _pending.clear()
    items = []
    for key, p in profiles.items():
        if demo:
            msg = {
                "tun_network": "地址池覆盖缺口（示例）",
                "stale_proxy": "发现残留失效代理端口（示例）",
                "codex_env": "发现 2 行错误端口（示例）",
                "gemini_flags": "兼容性待确认（示例）",
                "windows_store": "无双开冲突（示例）",
                "conflict_procs": "检测到 2 项冲突网络进程/服务（示例）",
                "proxy_stability": "发现锁定单节点、TUN MTU=9000（示例）",
                "tcp_ports": "动态端口池偏小（示例）",
                "bg_keepalive": "检测到物理网卡节能开启（示例）",
            }[key]
            cands = (
                [
                    dict(
                        kind="process",
                        key="demo:1",
                        family="Clash Verge",
                        name="verge-mihomo.exe",
                        pid=4120,
                        create_time=0.0,
                        exe="",
                        tag="孤儿残留（主程序已退）",
                        orphan=True,
                        ports=[7897],
                        nics=[],
                        evidence="监听端口 7897",
                        requires_admin=False,
                    ),
                    dict(
                        kind="service",
                        key="demo:2",
                        family="Clash Verge",
                        name="clash-verge-service",
                        service_name="clash-verge-service",
                        pid=5100,
                        create_time=0.0,
                        exe="",
                        tag="后台服务（需 UAC 临时停止）",
                        orphan=True,
                        ports=[],
                        nics=[],
                        evidence="系统服务运行中（本次停止不改开机自启）",
                        requires_admin=True,
                    ),
                ]
                if key == "conflict_procs"
                else []
            )
            items.append(
                DiagnosisItem(
                    key,
                    p.module.TITLE,
                    Status.OK if key == "windows_store" else Status.WARN,
                    msg,
                    [Evidence("数据来源", "虚构示例")],
                    [RepairAction("demo", "预览示例")],
                    candidates=cands,
                )
            )
            continue
        try:
            items.append(p.diagnose())
        except Blocked as e:
            items.append(DiagnosisItem(key, p.module.TITLE, Status.WARN, str(e)))
        except Exception as exc:
            tb = exc.__traceback__
            while tb and tb.tb_next:
                tb = tb.tb_next
            where = (
                f"{Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}"
                if tb
                else "unknown"
            )
            detail = redact(str(exc)).strip()[:140] or "无附加信息"
            items.append(
                DiagnosisItem(
                    key,
                    p.module.TITLE,
                    Status.UNVERIFIED,
                    f"检测未完成（{type(exc).__name__} · 请展开证据核对）",
                    [
                        Evidence("异常类型", type(exc).__name__),
                        Evidence("失败位置", where),
                        Evidence("脱敏详情", detail),
                    ],
                )
            )
    return DiagnosisReport(items, demo)


def build_plan(item_id, options=None):
    options = dict(options or {})
    if _demo or options.get("demo") or options.get("action") == "demo":
        return RepairPlan(
            item_id,
            "演示模式，禁止写入",
            (RepairAction("demo", "演示"),),
            (DiffLine("示例", 1, "未修复", "已修复"),),
        )
    try:
        p = profiles[item_id]
        op = p.plan(options)
        plan = RepairPlan(
            item_id, op.summary, (op.action,), tuple(op.diffs), secrets.token_hex(16)
        )
        with _lock:
            _pending.clear()
            _pending[plan.token] = (plan, p, op, time.monotonic() + 300)
        return plan
    except Blocked as e:
        return RepairPlan(item_id, str(e))
    except Exception:
        return RepairPlan(item_id, "无法安全生成预览，请重新诊断")


def apply_plan(plan, confirm=False):
    if confirm is not True:
        return VerifyResult(Status.AUTH_REQUIRED, "请确认本次操作")
    with _lock:
        item = _pending.pop(plan.token, None)
        if not item or plan != item[0] or time.monotonic() > item[3] or _demo:
            return VerifyResult(Status.WARN, "预览无效或过期，请重新生成")
        try:
            return item[1].apply(item[2])
        except Blocked as e:
            return VerifyResult(Status.WARN, str(e))
        except Exception:
            return VerifyResult(
                Status.ERROR, "未完成，权限、备份或验证失败，请核对历史"
            )


def list_history():
    return [] if _demo else tx.history()


def rollback_entry(entry_id):
    with _lock:
        try:
            entry = next(v for v in list_history() if v.entry_id == entry_id)
            profiles[entry.item_id].rollback(entry_id)
            return VerifyResult(Status.OK, "已恢复，请重启对应应用复测")
        except Blocked as e:
            return VerifyResult(Status.WARN, str(e))
        except Exception:
            return VerifyResult(Status.ERROR, "恢复未完成，请核对备份和权限")

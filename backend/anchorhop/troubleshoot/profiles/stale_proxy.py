"""P1: Read-only detection & reversible cleanup for stale/dead local Windows system proxy."""

import socket
import psutil

from .. import win_proxy as wp
from ..models import (
    Blocked,
    DiagnosisItem,
    DiffLine,
    Evidence,
    RepairAction,
    Status,
    VerifyResult,
)
from ..registry import Operation

ID = "stale_proxy"
TITLE = "失效 / 残留本机系统代理"
CLEAR = RepairAction("clear_stale", "清理失效本机系统代理")


def listening_ports():
    """Return set of local TCP listening ports across IPv4/IPv6."""
    ports = set()
    try:
        for c in psutil.net_connections("tcp"):
            if c.status == psutil.CONN_LISTEN and c.laddr:
                ports.add(c.laddr.port)
    except (psutil.Error, OSError):
        return None
    return ports


def port_alive(port, active_ports=None):
    if active_ports is not None:
        return port in active_ports
    for host in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=0.6):
                return True
        except OSError:
            continue
    return False


def discover():
    s = wp.settings()
    endpoints, all_local = wp.parse_proxy_endpoints(s.get("server", ""))
    active = listening_ports() if (endpoints and all_local) else None
    unique_ports = sorted({p for _, p in endpoints}) if all_local else []
    dead_ports = [p for p in unique_ports if not port_alive(p, active)]
    live_ports = [p for p in unique_ports if p not in dead_ports]
    return dict(
        settings=s,
        endpoints=endpoints,
        all_local=all_local,
        dead_ports=dead_ports,
        live_ports=live_ports,
    )


def classify(d):
    s = d["settings"]
    server = str(s.get("server") or "").strip()
    pac = str(s.get("pac") or "").strip()
    enabled = bool(s.get("enabled"))
    if pac:
        return "pac", Status.OK, "检测到 PAC 自动配置，保守跳过不修改"
    if not server:
        return "clean", Status.OK, "未发现失效或残留系统代理"
    if not d["all_local"]:
        return "remote", Status.OK, "检测到远端 / 企业代理，保守跳过不修改"
    if not enabled:
        return (
            "residual",
            Status.WARN,
            "系统代理已关闭，但注册表仍残留旧代理地址（可能影响 Steam 等程序）",
        )
    if d["dead_ports"] and not d["live_ports"]:
        return (
            "dead",
            Status.ERROR,
            f"系统代理指向无人监听的本机端口（{', '.join(map(str, d['dead_ports']))}），会导致联网失败",
        )
    return "live", Status.OK, "系统代理指向的本机端口监听正常，无需清理"


def diagnose():
    d = discover()
    kind, status, msg = classify(d)
    s = d["settings"]
    ev = [
        Evidence("ProxyEnable", "1（开启）" if s.get("enabled") else "0（关闭）"),
        Evidence("ProxyServer", s.get("server") or "（空）"),
        Evidence("PAC 自动配置", "已配置（跳过）" if s.get("pac") else "未配置"),
        Evidence(
            "监听端口核查",
            f"无人监听：{d['dead_ports']} / 正常监听：{d['live_ports']}"
            if d["all_local"]
            else "非本机回环或为空",
        ),
    ]
    actions = [CLEAR] if kind in ("residual", "dead") else []
    return DiagnosisItem(ID, TITLE, status, msg, ev, actions)


def undo(effect):
    if effect.get("kind") != "stale_proxy":
        raise Blocked("未知回滚类型")
    wp.apply_stale(effect, restore=True)


def plan(options):
    d = discover()
    kind, _, _ = classify(d)
    if kind not in ("residual", "dead"):
        raise Blocked("当前无需要安全清理的失效本机系统代理")
    before = dict(d["settings"])
    after = dict(before, enabled=False, server="")
    diffs = []
    if before["enabled"]:
        diffs.append(DiffLine("HKCU Internet Settings", 0, "ProxyEnable = 1", "0"))
    diffs.append(
        DiffLine("HKCU Internet Settings", 0, f"ProxyServer = {before['server']}", "（空）")
    )
    effect = dict(kind="stale_proxy", before=before, after=after)

    def guard():
        if wp.settings() != before:
            raise Blocked("系统代理在预览后已发生变化，请重新诊断")

    def execute(e):
        wp.apply_stale(e, restore=False)

    def verify():
        now = wp.settings()
        if now == after:
            return VerifyResult(
                Status.OK,
                "已清理失效本机系统代理并刷新 WinINet（39/37），支持一键回滚",
            )
        return VerifyResult(Status.UNVERIFIED, "已执行清理，但回读状态与预期不完全一致")

    summary = (
        "关闭失效本机系统代理、清空残留地址并刷新 WinINet（39/37）"
        if kind == "dead"
        else "清空关闭状态下的残留 ProxyServer 并刷新 WinINet（39/37）"
    )
    return Operation(summary, CLEAR, diffs, [], verify, guard, effect, execute, undo)

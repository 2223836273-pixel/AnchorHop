"""08: Windows IPv4 TCP dynamic port range detection & reversible expansion."""

import re
import subprocess

import psutil

from .. import elevated, win_proxy as wp
from ..models import (
    Blocked,
    DiagnosisItem,
    DiffLine,
    Evidence,
    RepairAction,
    Status,
    VerifyResult,
)
from ..registry import Operation, choose

ID = "tcp_ports"
TITLE = "Windows TCP 动态端口池"
EXPAND = RepairAction("expand_ports", "将 TCP 动态端口池扩充至 50,000", True)
TARGET_START = 10000
TARGET_NUM = 50000
MIN_HEALTHY_PORTS = 30000


def parse_dynamic_port_output(text):
    """Parse Start Port and Number of Ports from locale-independent netsh output."""
    nums = []
    for line in str(text or "").splitlines():
        if ":" in line:
            rhs = line.split(":", 1)[1].strip()
            m = re.match(r"^(\d+)$", rhs)
            if m:
                nums.append(int(m.group(1)))
    if len(nums) >= 2:
        return nums[0], nums[1]
    return None, None


def read_dynamic_port_tcp():
    netsh = wp.SYSTEM / "netsh.exe"
    if not netsh.is_file():
        return None, None
    try:
        raw = wp.query(netsh, "int", "ipv4", "show", "dynamicport", "tcp")
    except (OSError, subprocess.SubprocessError):
        return None, None
    return parse_dynamic_port_output(raw)


def count_time_wait():
    try:
        return sum(
            1 for c in psutil.net_connections("tcp") if c.status == psutil.CONN_TIME_WAIT
        )
    except (psutil.Error, OSError):
        return None


def port_alerts_window(hours=168):
    wevt = wp.SYSTEM / "wevtutil.exe"
    if not wevt.is_file():
        return None
    ms = int(hours) * 3600 * 1000
    query = (
        "*[System[(EventID=4227 or EventID=4266) "
        f"and TimeCreated[timediff(@SystemTime) <= {ms}]]]"
    )
    try:
        out = subprocess.check_output(
            [str(wevt), "qe", "System", f"/q:{query}", "/c:20", "/f:text"],
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stderr=subprocess.DEVNULL,
        ).decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    return sum(1 for line in out.splitlines() if line.strip().startswith("Event["))


def discover():
    start, num = read_dynamic_port_tcp()
    tw = count_time_wait()
    alerts_24h = port_alerts_window(24)
    alerts_7d = port_alerts_window(168)
    return dict(
        start=start,
        num=num,
        time_wait=tw,
        alerts_24h=alerts_24h,
        alerts_7d=alerts_7d,
    )


def diagnose():
    d = discover()
    start, num = d["start"], d["num"]
    if start is None or num is None:
        return DiagnosisItem(
            ID,
            TITLE,
            Status.UNVERIFIED,
            "未能读取 Windows IPv4 TCP 动态端口范围",
        )
    small = num < MIN_HEALTHY_PORTS
    need_expand = num < TARGET_NUM
    recent_24h = isinstance(d["alerts_24h"], int) and d["alerts_24h"] > 0
    recent_7d = isinstance(d["alerts_7d"], int) and d["alerts_7d"] > 0

    ev = [
        Evidence("当前端口范围", f"起始 {start} · 数量 {num}（结束 {start + num - 1}）"),
        Evidence(
            "当前 TIME_WAIT",
            f"{d['time_wait']} 条" if d["time_wait"] is not None else "未获取",
        ),
        Evidence(
            "端口耗尽告警（24h / 7d）",
            f"24 小时 {d['alerts_24h']} 次 / 近 7 天 {d['alerts_7d']} 次（Event ID 4227/4266）"
            if d["alerts_7d"] is not None
            else "未获取（日志权限受限）",
        ),
    ]
    actions = [EXPAND] if (need_expand and (small or recent_7d or recent_24h)) else []
    if recent_24h:
        status = Status.ERROR if need_expand else Status.WARN
        msg = (
            f"最近 24 小时出现 {d['alerts_24h']} 次端口耗尽告警，建议扩充动态端口池"
            if need_expand
            else f"端口池已达 {num}，但最近 24 小时仍有 {d['alerts_24h']} 次 4227/4266 告警，请排查高并发进程"
        )
    elif small:
        status = Status.WARN
        msg = (
            f"动态端口池偏小（仅 {num} 个）"
            + (f"且近 7 天出现 {d['alerts_7d']} 次 4227/4266 告警" if recent_7d else "")
            + "，易触发短时大面积建连超时"
        )
    elif recent_7d and need_expand:
        status = Status.WARN
        msg = f"当前端口池 {num} 个，近 7 天出现 {d['alerts_7d']} 次 4227/4266 告警，建议扩充至 {TARGET_NUM}"
    elif recent_7d:
        status = Status.OK
        msg = f"TCP 动态端口池已达 {num} 个（近 7 天含 {d['alerts_7d']} 次历史 4227/4266 告警，最近 24 小时无新告警，无需重复扩充）"
    else:
        status = Status.OK
        msg = f"TCP 动态端口池充足（{num} 个），近 7 天无耗尽告警"
    return DiagnosisItem(ID, TITLE, status, msg, ev, actions)


def undo(effect):
    if effect.get("kind") != "tcp_dynamic_port":
        raise Blocked("未知回滚类型")
    elevated.set_dynamic_port_tcp(effect["before_start"], effect["before_num"])
    s, n = read_dynamic_port_tcp()
    if (s, n) != (effect["before_start"], effect["before_num"]):
        raise Blocked("还原动态端口池后回读不一致")


def plan(options):
    choose(options, [EXPAND])
    d = discover()
    start, num = d["start"], d["num"]
    if start is None or num is None:
        raise Blocked("无法读取当前 TCP 动态端口范围")
    if num >= TARGET_NUM and start == TARGET_START:
        raise Blocked("TCP 动态端口池已是目标值，无需修改")

    effect = dict(
        kind="tcp_dynamic_port",
        before_start=start,
        before_num=num,
        after_start=TARGET_START,
        after_num=TARGET_NUM,
    )

    def execute(e):
        elevated.set_dynamic_port_tcp(e["after_start"], e["after_num"])

    def verify():
        s, n = read_dynamic_port_tcp()
        if (s, n) == (TARGET_START, TARGET_NUM):
            return VerifyResult(
                Status.OK,
                f"已将 TCP 动态端口池扩充为 {s} 起 {n} 个，支持一键回滚回 {start} / {num}",
            )
        return VerifyResult(Status.UNVERIFIED, f"已执行扩充，但回读为 {s} / {n}")

    return Operation(
        f"将 IPv4 TCP 动态端口池从 {start} 起 {num} 个扩充为 {TARGET_START} 起 {TARGET_NUM} 个（不断网，支持一键回滚）",
        EXPAND,
        [
            DiffLine(
                "Windows TCP/IP DynamicPort",
                0,
                f"start={start}, num={num}",
                f"start={TARGET_START}, num={TARGET_NUM}",
            )
        ],
        [],
        verify,
        effect=effect,
        execute=execute,
        undo=undo,
    )

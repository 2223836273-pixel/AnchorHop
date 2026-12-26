import subprocess, psutil, win32gui, win32process, time
from ... import control
from .. import elevated, tun, win_proxy as wp, listeners as ls
from ..models import (
    Status,
    Blocked,
    DiagnosisItem,
    RepairAction,
    VerifyResult,
    Evidence,
    DiffLine,
)
from ..registry import Operation, choose

ID = "windows_store"
TITLE = "Microsoft Store 与系统代理"
DISABLE = RepairAction("disable_proxy", "关闭 FlClash 托管的双开代理")
EXEMPT = RepairAction("exempt", "仅对商店允许本机回环", True)
RESTART = RepairAction("restart", "请求正常关闭并重新打开商店")


def instances():
    visible = set()

    def collect(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h):
            visible.add(win32process.GetWindowThreadProcessId(h)[1])

    win32gui.EnumWindows(collect, None)
    out = []
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() == "winstore.app.exe":
            try:
                if "\\windowsapps\\microsoft.windowsstore_" in p.exe().lower():
                    out.append((p.pid, p.create_time(), p.pid in visible))
            except psutil.Error:
                continue
    return out


def installed():
    cmd = (
        "if(Get-AppxPackage Microsoft.WindowsStore | Where-Object PackageFamilyName -eq '"
        + wp.PFN
        + "'){ 'Installed' }"
    )
    return "Installed" in wp.query(
        wp.SYSTEM / "WindowsPowerShell/v1.0/powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "$ErrorActionPreference='Stop';" + cmd,
    )


def discover():
    if not installed():
        return None
    try:
        _, _, _, s, opts = control.read_pref()
    except Exception:
        s, opts = {}, {}
    try:
        ex = wp.exempt()
    except Exception:
        ex = None
    try:
        svcs = [
            v.name()
            for v in psutil.win_service_iter()
            if any(k in v.name().lower() for k in ("clash-verge", "clash_verge"))
        ]
    except (psutil.Error, OSError):
        svcs = []
    return dict(
        network=s.get("networkProps", {}).get("systemProxy"),
        vpn=s.get("vpnProps", {}).get("systemProxy"),
        tun=bool((ls.config().get("tun") or {}).get("enable")),
        port=opts.get("mixed-port"),
        settings=wp.settings(),
        winhttp=wp.winhttp(),
        exempt=ex,
        apps=instances(),
        services=svcs,
    )


def owned(d):
    s = d["settings"]
    return bool(
        (d.get("network") is True or d.get("vpn") is True)
        and s["enabled"]
        and not s["pac"]
        and d["port"]
        and wp.port(s) == d["port"]
        and any(
            c["port"] == d["port"] and c["process"] == "flclashcore.exe"
            for c in ls.candidates()
        )
    )


def diagnose():
    d = discover()
    if d is None:
        return DiagnosisItem(ID, TITLE, Status.NA, "未安装商店")
    s = d["settings"]
    double = d["tun"] and s["enabled"]
    hidden = bool(d["apps"]) and not any(a[2] for a in d["apps"])
    ev = [
        Evidence("TUN / 系统代理 / PAC", str((d["tun"], s["enabled"], bool(s["pac"])))),
        Evidence("networkProps / vpnProps", str((d["network"], d["vpn"]))),
        Evidence("WinHTTP", d["winhttp"]),
        Evidence(
            "商店回环",
            "已允许"
            if d["exempt"] is True
            else "未豁免，纯 TUN 通常无需添加"
            if d["exempt"] is False
            else "未获取（CheckNetIsolation 受限）",
        ),
        Evidence("共存服务（只读）", ", ".join(d["services"]) or "未检测到"),
    ]
    actions = []
    if double and owned(d):
        actions.append(DISABLE)
    if d["exempt"] is False:
        actions.append(EXEMPT)
    if hidden:
        actions.append(RESTART)
    return DiagnosisItem(
        ID,
        TITLE,
        Status.WARN if double or hidden or s["pac"] else Status.OK,
        "检测到双开"
        if double
        else "后台运行，未检测到主窗口"
        if hidden
        else "请核对 PAC"
        if s["pac"]
        else "未发现明显冲突",
        ev,
        actions,
    )


def undo(e):
    if e["kind"] == "store":
        if wp.exempt():
            elevated.store(True)
        if wp.exempt():
            raise Blocked("回环权限恢复未确认")
    elif e["kind"] == "proxy":
        wp.change(e, True)
    else:
        raise Blocked("未知操作")


def rollback_guard(key):
    r = next(r for r in tun.tx.records() if r["view"]["entry_id"] == key)
    data = tun.tx.details(r)
    if data["files"]:
        tun.closed()
    if (
        data["effect"]
        and data["effect"]["kind"] == "store"
        and r["view"]["state"] != "applied"
    ):
        raise Blocked("权限归属未确认，请人工核对")


def restart(apps):
    if not apps or instances() != apps or any(a[2] for a in apps):
        raise Blocked("窗口状态已变化")
    pids = {a[0] for a in apps}

    def close(h, _):
        if win32process.GetWindowThreadProcessId(h)[1] in pids:
            win32gui.PostMessage(h, 16, 0, 0)

    win32gui.EnumWindows(close, None)
    for _ in range(20):
        if not instances():
            break
        time.sleep(0.25)
    else:
        raise Blocked("商店未退出，请手动关闭，未强杀")
    subprocess.Popen([str(wp.SYSTEM.parent / "explorer.exe"), "ms-windows-store:"])


def verify():
    for _ in range(15):
        if any(a[2] for a in instances()):
            return VerifyResult(Status.OK, "已出现商店窗口，内容加载请人工核对")
        time.sleep(0.3)
    return VerifyResult(Status.UNVERIFIED, "未确认商店主窗口")


def plan(options):
    action = choose(options, [DISABLE, EXEMPT, RESTART])
    d = discover()
    if not d:
        raise Blocked("未安装商店")
    if action == RESTART:
        return Operation(
            "请求关闭后台商店并重新打开，不强杀进程",
            RESTART,
            [],
            [],
            verify,
            immediate=lambda: restart(d["apps"]),
        )
    if action == EXEMPT:
        if d["exempt"]:
            raise Blocked("已存在豁免，不接管")
        return Operation(
            "仅当已证实本机回环受阻时启用",
            EXEMPT,
            [DiffLine(wp.PFN, 0, "隔离", "允许回环")],
            [],
            lambda: VerifyResult(
                Status.OK if wp.exempt() else Status.UNVERIFIED,
                "仅核验豁免名单，商店加载需复测",
            ),
            effect={"kind": "store"},
            execute=lambda e: elevated.store(),
            undo=undo,
        )
    if not (d["tun"] and owned(d)):
        raise Blocked("未确认双开或代理归属，禁止修改")
    diff = []

    def change(s, opts):
        if opts.get("mixed-port") != d["port"] or not any(
            s.get(name, {}).get("systemProxy") is True
            for name in ("networkProps", "vpnProps")
        ):
            raise Blocked("设置已变化")
        for name in ("networkProps", "vpnProps"):
            if s.get(name, {}).get("systemProxy") is True:
                s[name]["systemProxy"] = False
                diff.append(
                    DiffLine(
                        "shared_preferences.json",
                        0,
                        name + ".systemProxy=true",
                        "false",
                    )
                )

    edit = tun.preferences(change)
    diff.append(
        DiffLine("Internet Settings", 0, "ProxyEnable=1", "0（退出时若已关闭则跳过）")
    )

    def guard():
        tun.closed()
        if wp.settings() not in (d["settings"], dict(d["settings"], enabled=False)):
            raise Blocked("系统代理归属有变化")

    def apply(e):
        guard()
        wp.change(e)

    return Operation(
        "请先正常退出 FlClash，再关闭托管代理",
        DISABLE,
        diff,
        [edit],
        lambda: VerifyResult(Status.UNVERIFIED, "请重启客户端，分别复测 TUN 和商店"),
        guard,
        dict(kind="proxy", skip_if_off=True, settings=d["settings"]),
        apply,
        undo,
    )

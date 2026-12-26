"""09: Background long-connection & power-saving diagnostics (Sleep / NIC EEE / Muse perms)."""

import json
import os
from pathlib import Path
import re
import subprocess
import winreg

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

ID = "bg_keepalive"
TITLE = "后台长连接与节能环境"
FIX_SLEEP = RepairAction("fix_sleep", "接通电源时设为从不自动睡眠")
FIX_BG_PERM = RepairAction("fix_bg_perm", "允许 Muse 在 Windows 后台运行")
FIX_NIC_POWER = RepairAction("fix_nic_power", "关闭物理网卡节能省电项", True)

BG_REG_BASE = r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications"
NIC_HINTS_SKIP = ("flclash", "clash", "mihomo", "tailscale", "wireguard", "wintun", "tap", "miniport", "virtual", "loopback", "hyper-v", "vethernet")


def _read_power_ac_seconds(subgroup, setting):
    pcfg = wp.SYSTEM / "powercfg.exe"
    if not pcfg.is_file():
        return None
    try:
        raw = wp.query(pcfg, "/query", "SCHEME_CURRENT", subgroup, setting)
    except (OSError, subprocess.SubprocessError):
        return None
    hex_vals = re.findall(r"0x([0-9a-fA-F]{8})", raw)
    # powercfg /query prints min, max, increment, then AC index (and optional DC index).
    if len(hex_vals) >= 4:
        return int(hex_vals[3], 16)
    return None


def _set_ac_standby_minutes(minutes):
    pcfg = wp.SYSTEM / "powercfg.exe"
    if not pcfg.is_file():
        raise Blocked("未找到 powercfg.exe")
    res = subprocess.run(
        [str(pcfg), "/change", "standby-timeout-ac", str(int(minutes))],
        capture_output=True,
        timeout=8,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if res.returncode != 0:
        raise Blocked("修改交流电睡眠超时失败")


def _active_nic_power_props():
    script = (
        "$nic = Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | Select-Object Name, InterfaceDescription; "
        "$out = @(); "
        "foreach($n in @($nic)){ "
        "  $props = Get-NetAdapterAdvancedProperty -Name $n.Name -ErrorAction SilentlyContinue | "
        "    Where-Object { $_.RegistryKeyword -in @('*EEE','EnableGreenEthernet','PowerSavingMode') } | "
        "    Select-Object DisplayName, DisplayValue, RegistryKeyword, @{N='RegVal';E={ ($_.RegistryValue | Select-Object -First 1) }}; "
        "  $out += [pscustomobject]@{ name=$n.Name; desc=$n.InterfaceDescription; props=@($props) } "
        "}; "
        "$out | ConvertTo-Json -Depth 4"
    )
    try:
        raw = wp.query(
            wp.SYSTEM / "WindowsPowerShell/v1.0/powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script,
        ).strip()
        if not raw:
            return None, []
        parsed = json.loads(raw)
        items = [parsed] if isinstance(parsed, dict) else list(parsed)
    except Exception:
        return None, []

    for item in items:
        name = str(item.get("name") or "")
        desc = str(item.get("desc") or "")
        combo = (name + " " + desc).casefold()
        if any(h in combo for h in NIC_HINTS_SKIP):
            continue
        return name, list(item.get("props") or [])
    return None, []


def _muse_status():
    localapp = Path(os.environ.get("LOCALAPPDATA") or "")
    pkg_dir = None
    pkgs = localapp / "Packages"
    if pkgs.is_dir():
        for p in pkgs.glob("Facebook.Muse_*"):
            if p.is_dir():
                pkg_dir = p
                break
    if not pkg_dir:
        return dict(installed=False, pfn="", disabled=False, parked_hits=0)
    pfn = pkg_dir.name
    disabled = False
    disabled_by_user = False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, BG_REG_BASE + "\\" + pfn) as k:
            for nm in ("Disabled", "DisabledByUser"):
                try:
                    val = int(winreg.QueryValueEx(k, nm)[0])
                    if nm == "Disabled":
                        disabled = bool(val)
                    else:
                        disabled_by_user = bool(val)
                except FileNotFoundError:
                    pass
    except FileNotFoundError:
        pass

    parked_hits = 0
    dbg = pkg_dir / "LocalState" / "logs" / "debug.jsonl"
    if dbg.is_file():
        try:
            with dbg.open("rb") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 1572864))
                tail = f.read().decode("utf-8", errors="ignore")
                parked_hits = tail.count("parked=held_")
        except OSError:
            pass
    return dict(
        installed=True,
        pfn=pfn,
        disabled=bool(disabled or disabled_by_user),
        raw_disabled=disabled,
        raw_disabled_by_user=disabled_by_user,
        parked_hits=parked_hits,
    )


def _set_muse_bg_reg(pfn, disabled, disabled_by_user):
    key_path = BG_REG_BASE + "\\" + pfn
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as k:
        winreg.SetValueEx(k, "Disabled", 0, winreg.REG_DWORD, int(bool(disabled)))
        winreg.SetValueEx(
            k, "DisabledByUser", 0, winreg.REG_DWORD, int(bool(disabled_by_user))
        )


def discover():
    ac_standby = _read_power_ac_seconds("SUB_SLEEP", "STANDBYIDLE")
    ac_display = _read_power_ac_seconds("SUB_VIDEO", "VIDEOIDLE")
    nic_name, nic_props = _active_nic_power_props()
    enabled_nic_props = [
        p for p in nic_props if str(p.get("RegVal") or "").strip() not in ("", "0")
    ]
    muse = _muse_status()
    return dict(
        ac_standby_sec=ac_standby,
        ac_display_sec=ac_display,
        nic_name=nic_name,
        nic_props=nic_props,
        enabled_nic_props=enabled_nic_props,
        muse=muse,
    )


def diagnose():
    d = discover()
    issues = []
    actions = []

    sleep_on = isinstance(d["ac_standby_sec"], int) and d["ac_standby_sec"] > 0
    if sleep_on:
        issues.append(f"接电睡眠 {d['ac_standby_sec'] // 60} 分钟")
        actions.append(FIX_SLEEP)

    muse = d["muse"]
    if muse["installed"] and muse["disabled"]:
        issues.append("Muse 后台运行权限被禁用")
        actions.append(FIX_BG_PERM)

    if d["nic_name"] and d["enabled_nic_props"]:
        issues.append(f"网卡 {d['nic_name']} 开启了 {len(d['enabled_nic_props'])} 项节能")
        actions.append(FIX_NIC_POWER)

    def _fmt_sec(sec):
        if sec is None:
            return "未获取"
        return "从不" if sec == 0 else f"{sec // 60} 分钟（{sec}s）"

    ev = [
        Evidence(
            "交流电自动睡眠 / 息屏",
            f"睡眠：{_fmt_sec(d['ac_standby_sec'])} · 息屏：{_fmt_sec(d['ac_display_sec'])}",
        ),
        Evidence(
            "活跃物理网卡节能项",
            f"{d['nic_name']} 已开启："
            + "、".join(
                f"{p.get('DisplayName') or p.get('RegistryKeyword')}({p.get('RegistryKeyword')})"
                for p in d["enabled_nic_props"]
            )
            if d["enabled_nic_props"]
            else f"{d['nic_name'] or '未检测到'} 节能项均已关闭",
        ),
    ]
    if muse["installed"]:
        ev.append(
            Evidence(
                "Muse Windows 后台权限",
                "已禁用（建议允许后台运行）" if muse["disabled"] else "正常（未被系统后台权限禁用）",
            )
        )
        ev.append(
            Evidence(
                "Muse 自身后台泊车日志（只读）",
                f"近期日志检测到 {muse['parked_hits']} 次 parked=held_（Muse 原生后台省电/防唤醒机制，需在 Muse 客户端内手动核对 Keep computer awake）"
                if muse["parked_hits"] > 0
                else "近期未见 parked=held_（如需后台常驻，请在 Muse 客户端内手动核对 Keep computer awake）",
            )
        )

    status = Status.WARN if issues else Status.OK
    summary = (
        "检测到 " + "、".join(issues) + "（Muse 自身 Keep computer awake 需在客户端内手动开启）"
        if issues
        else "Windows 睡眠、网卡节能与后台权限未见明显阻断（Muse 自身机制请以客户端内设置为准）"
    )
    return DiagnosisItem(ID, TITLE, status, summary, ev, actions)


def undo(effect):
    kind = effect.get("kind")
    if kind == "ac_sleep":
        _set_ac_standby_minutes(effect["before_min"])
        return
    if kind == "muse_bg_perm":
        _set_muse_bg_reg(
            effect["pfn"],
            effect["before_disabled"],
            effect["before_disabled_by_user"],
        )
        return
    if kind == "nic_power":
        elevated.set_nic_power_saving(effect["adapter"], effect["before_props"])
        return
    raise Blocked("未知回滚类型")


def plan(options):
    action = choose(options, [FIX_SLEEP, FIX_BG_PERM, FIX_NIC_POWER])
    d = discover()

    if action == FIX_SLEEP:
        sec = d["ac_standby_sec"]
        if not (isinstance(sec, int) and sec > 0):
            raise Blocked("当前接通电源已是从不睡眠，无需修改")
        before_min = max(1, sec // 60)
        effect = dict(kind="ac_sleep", before_min=before_min, after_min=0)
        return Operation(
            "将当前电源方案接通电源时的自动睡眠改为「从不」，防止后台长连接因系统睡眠中断（支持一键回滚）",
            FIX_SLEEP,
            [DiffLine("Windows 电源方案 (AC)", 0, f"{before_min} 分钟后睡眠", "从不睡眠 (0)")],
            [],
            lambda: VerifyResult(
                Status.OK
                if _read_power_ac_seconds("SUB_SLEEP", "STANDBYIDLE") == 0
                else Status.UNVERIFIED,
                "已设为接电从不睡眠，支持一键回滚",
            ),
            effect=effect,
            execute=lambda e: _set_ac_standby_minutes(e["after_min"]),
            undo=undo,
        )

    if action == FIX_BG_PERM:
        muse = d["muse"]
        if not muse["installed"] or not muse["disabled"]:
            raise Blocked("Muse 未安装或后台权限未被禁用，无需修改")
        effect = dict(
            kind="muse_bg_perm",
            pfn=muse["pfn"],
            before_disabled=bool(muse.get("raw_disabled")),
            before_disabled_by_user=bool(muse.get("raw_disabled_by_user")),
        )
        return Operation(
            "解除 Windows 注册表对 Muse 后台运行的禁用标记（支持一键回滚；Muse 自身 Keep computer awake 仍需在客户端内手动开启）",
            FIX_BG_PERM,
            [DiffLine(f"HKCU BackgroundAccess\\{muse['pfn']}", 0, "已禁用", "允许后台运行 (0)")],
            [],
            lambda: VerifyResult(
                Status.OK if not _muse_status()["disabled"] else Status.UNVERIFIED,
                "已允许 Muse 在 Windows 后台运行，支持一键回滚",
            ),
            effect=effect,
            execute=lambda e: _set_muse_bg_reg(e["pfn"], False, False),
            undo=undo,
        )

    # FIX_NIC_POWER
    if not d["nic_name"] or not d["enabled_nic_props"]:
        raise Blocked("未检测到已开启的物理网卡节能项")
    before_props = {
        str(p["RegistryKeyword"]): str(p["RegVal"]) for p in d["enabled_nic_props"]
    }
    after_props = {k: "0" for k in before_props}
    diffs = [
        DiffLine(
            f"网卡 · {d['nic_name']}",
            0,
            f"{p.get('DisplayName') or p['RegistryKeyword']} = {p.get('DisplayValue') or p['RegVal']}",
            "关闭 (0)",
        )
        for p in d["enabled_nic_props"]
    ]
    effect = dict(
        kind="nic_power",
        adapter=d["nic_name"],
        before_props=before_props,
        after_props=after_props,
    )
    return Operation(
        f"关闭物理网卡「{d['nic_name']}」的节能省电项。注意：驱动应用设置时物理网卡可能短暂重连 1–3 秒，支持一键回滚。",
        FIX_NIC_POWER,
        diffs,
        [],
        lambda: VerifyResult(
            Status.OK
            if not discover()["enabled_nic_props"]
            else Status.UNVERIFIED,
            f"已关闭网卡 {d['nic_name']} 节能省电项，支持一键回滚",
        ),
        effect=effect,
        execute=lambda e: elevated.set_nic_power_saving(e["adapter"], e["after_props"]),
        undo=undo,
    )

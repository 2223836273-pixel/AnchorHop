"""Conflict network process & service cleanup MVP (proxy / VPN / accelerator families only)."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import time

import psutil
import win32gui
import win32process

from ...core import BASE
from .. import elevated, privacy, win_proxy as wp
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

ID = "conflict_procs"
TITLE = "冲突网络进程与服务清理"
CLEAN = RepairAction("cleanup", "选择并清理冲突进程 / 服务")
DISABLE_AUTO = RepairAction("disable_autostart", "停用冲突服务与自启任务（可回滚）")

# Hard uncheckable whitelist: Windows core, security, drivers, AnchorHop & active FlClash.
HARD_WHITELIST = frozenset(
    {
        "system",
        "system idle process",
        "registry",
        "smss.exe",
        "csrss.exe",
        "wininit.exe",
        "services.exe",
        "lsass.exe",
        "svchost.exe",
        "explorer.exe",
        "dwm.exe",
        "conhost.exe",
        "taskhostw.exe",
        "winlogon.exe",
        "spoolsv.exe",
        "fontdrvhost.exe",
        "sihost.exe",
        "ctfmon.exe",
        "runtimebroker.exe",
        "searchhost.exe",
        "msmpeng.exe",
        "securityhealthservice.exe",
        "nvdisplay.container.exe",
        "audiodg.exe",
        "anchorhop.exe",
        "flclash.exe",
        "flclashcore.exe",
        "flclashhelperservice.exe",
    }
)
HARD_SERVICE_WHITELIST = frozenset({"flclashhelperservice"})

# Narrow allowlist of proxy / VPN / game-accelerator families ONLY.
FAMILIES = (
    dict(
        id="clash_verge",
        label="Clash Verge",
        gui=("clash-verge.exe",),
        helpers=("verge-mihomo.exe", "verge-mihomo-alpha.exe"),
        services=("clash_verge_service", "clash-verge-service"),
        tasks=("Clash Verge",),
        nic_hints=("clash", "verge"),
    ),
    dict(
        id="clash_nyanpasu",
        label="Clash Nyanpasu",
        gui=("clash-nyanpasu.exe",),
        helpers=("nyanpasu-mihomo.exe", "nyanpasu-clash-rs.exe"),
        services=("nyanpasu-service",),
        nic_hints=("nyanpasu",),
    ),
    dict(
        id="mihomo_other",
        label="其他 Clash / Mihomo 客户端",
        gui=("clash for windows.exe", "mihomo party.exe", "clash party.exe"),
        helpers=("clash-win64.exe", "mihomo.exe", "mihomo-alpha.exe", "clash-meta.exe"),
        services=("clash-core-service", "mihomo-party-service"),
        nic_hints=("mihomo", "clash"),
    ),
    dict(
        id="v2ray_singbox",
        label="v2rayN / Nekoray / sing-box",
        gui=("v2rayn.exe", "nekoray.exe", "nekobox.exe"),
        helpers=("xray.exe", "v2ray.exe", "sing-box.exe", "nekobox_core.exe"),
        services=("sing-box",),
        nic_hints=("sing-box", "nekoray", "nekobox", "v2ray"),
    ),
    dict(
        id="uu",
        label="UU 加速器",
        gui=("uu.exe", "uu_launcher.exe"),
        helpers=("uuwintun.exe", "uu_neths_helper.exe", "uu_ball.exe", "uu_cloudsyn.exe"),
        services=("uuservice",),
        nic_hints=("uu",),
    ),
    dict(
        id="accelerators",
        label="其他游戏加速器",
        gui=("leigod.exe", "leigod_launcher.exe", "qiyou.exe", "xunyou.exe"),
        helpers=("leigod_service.exe", "leigod_net.exe", "qiyou_service.exe", "xunyou_service.exe"),
        services=("leigodservice", "qiyouservice", "xunyouservice"),
        nic_hints=("leigod", "qiyou", "xunyou"),
    ),
    dict(
        id="vpn_tunnels",
        label="Tailscale / WireGuard / ZeroTier",
        gui=("tailscale-ipn.exe", "wireguard.exe", "zerotier_desktop_ui.exe"),
        helpers=("tailscaled.exe", "zerotier-one_x64.exe"),
        services=("tailscale", "wireguardmanager", "zerotieroneservice"),
        nic_hints=("tailscale", "wireguard", "zerotier"),
    ),
)


def _active_flclash_dirs():
    dirs = set()
    for p in psutil.process_iter(["name"]):
        try:
            name = (p.info["name"] or "").lower()
            if name in ("flclash.exe", "flclashcore.exe"):
                exe = p.exe()
                if exe:
                    dirs.add(str(Path(exe).resolve().parent).casefold())
        except (psutil.Error, OSError):
            continue
    return dirs


def _listening_by_pid():
    by_pid = {}
    try:
        for c in psutil.net_connections("tcp"):
            if c.status == psutil.CONN_LISTEN and c.pid and c.laddr:
                by_pid.setdefault(c.pid, set()).add(c.laddr.port)
    except (psutil.Error, OSError):
        pass
    return by_pid


def _active_virtual_nics():
    nics = []
    try:
        for name, st in psutil.net_if_stats().items():
            if st.isup and "flclash" not in name.casefold():
                nics.append(name)
    except (psutil.Error, OSError):
        pass
    return nics


def _service_pids():
    """Return ({svc_name_lower: svc_info_dict}, {pid: svc_name}, {svc_name_lower: svc_info_dict})."""
    running = {}
    by_pid = {}
    all_known = {}
    try:
        for s in psutil.win_service_iter():
            try:
                low = s.name().lower()
                if low in HARD_SERVICE_WHITELIST:
                    continue
                if low not in elevated.STOPPABLE_SERVICES:
                    continue
                info = s.as_dict()
                all_known[low] = info
                if str(info.get("status") or "").lower() != "running":
                    continue
                running[low] = info
                if info.get("pid"):
                    by_pid[int(info["pid"])] = info.get("name") or s.name()
            except (psutil.Error, OSError):
                continue
    except (psutil.Error, OSError):
        pass
    return running, by_pid, all_known


def _scheduled_tasks(names):
    """Read-only check of whitelisted Windows scheduled tasks."""
    if not names:
        return []
    ps_names = ",".join("'" + str(n).replace("'", "''") + "'" for n in names)
    script = (
        f"$out=@(); foreach($n in @({ps_names})){{ "
        "$t=Get-ScheduledTask -TaskName $n -ErrorAction SilentlyContinue; "
        "if($t){ $out += [pscustomobject]@{ name=$t.TaskName; enabled=[bool]$t.Settings.Enabled; state=[string]$t.State } } "
        "}; $out | ConvertTo-Json -Depth 3"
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
            return []
        parsed = json.loads(raw)
        return [parsed] if isinstance(parsed, dict) else list(parsed)
    except Exception:
        return []


def _set_task_enabled(task_name, enabled):
    verb = "Enable-ScheduledTask" if enabled else "Disable-ScheduledTask"
    safe = str(task_name or "").strip()
    if not safe or any(ch in safe for ch in ("'", '"', "`", "$", ";", "\n", "\r")):
        raise Blocked("任务名包含不支持的字符")
    cmd = (
        "$ErrorActionPreference='Stop'; "
        f"{verb} -TaskName '{safe}' -ErrorAction Stop | Out-Null"
    )
    res = subprocess.run(
        [
            str(wp.SYSTEM / "WindowsPowerShell/v1.0/powershell.exe"),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            cmd,
        ],
        capture_output=True,
        timeout=10,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    if res.returncode != 0:
        raise Blocked(f"更新计划任务 {safe} 失败（可能需要管理员权限）")


def discover_autostart():
    """Return reversible autostart items: whitelisted conflict services & scheduled tasks."""
    running_svcs, _, all_svcs = _service_pids()
    svc_items = []
    seen_svcs = set()
    task_names = []
    for fam in FAMILIES:
        for svc_low in fam.get("services") or ():
            if svc_low in all_svcs and svc_low not in seen_svcs:
                seen_svcs.add(svc_low)
                info = all_svcs[svc_low]
                st_raw = str(info.get("start_type") or "").lower()
                is_run = svc_low in running_svcs
                if is_run or st_raw == "automatic":
                    start_type = {
                        "automatic": "Automatic",
                        "manual": "Manual",
                        "disabled": "Disabled",
                    }.get(st_raw, "Manual")
                    svc_items.append(
                        dict(
                            kind="service",
                            family=fam["label"],
                            name=info.get("name") or svc_low,
                            start_type=start_type,
                            was_running=is_run,
                        )
                    )
        for tn in fam.get("tasks") or ():
            if tn not in task_names:
                task_names.append(tn)
    task_items = [
        dict(kind="task", name=t["name"], enabled=bool(t.get("enabled")))
        for t in _scheduled_tasks(task_names)
        if t.get("enabled")
    ]
    return svc_items, task_items


def _is_orphan_parent(proc_info, all_procs):
    ppid = proc_info.get("ppid")
    ct = proc_info.get("create_time") or 0.0
    if not ppid or ppid not in all_procs:
        return True
    parent_ct = all_procs[ppid].get("create_time") or 0.0
    return parent_ct > ct + 0.5


def _append_log(lines):
    try:
        p = BASE / "doctor-backups" / "cleanup.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with p.open("a", encoding="utf-8") as f:
            for line in lines:
                f.write(f"[{stamp}] {privacy.redact(line)}\n")
    except OSError:
        pass


def discover():
    my_pid = os.getpid()
    fl_dirs = _active_flclash_dirs()
    listen_map = _listening_by_pid()
    active_nics = _active_virtual_nics()
    running_svcs, svc_pids, _ = _service_pids()

    all_procs = {}
    for p in psutil.process_iter(["pid", "ppid", "name", "create_time"]):
        try:
            info = p.info
            exe = ""
            try:
                exe = p.exe() or ""
            except (psutil.Error, OSError):
                exe = ""
            info = dict(info, exe=exe)
            all_procs[info["pid"]] = info
        except (psutil.Error, OSError):
            continue

    items = []
    seen_svcs = set()
    for fam in FAMILIES:
        gui_set = set(fam["gui"])
        helper_set = set(fam["helpers"])
        svc_set = set(fam["services"])
        fam_nics = [
            n
            for n in active_nics
            if any(h in n.casefold() for h in fam["nic_hints"])
        ]

        gui_running = False
        matched_procs = []
        for pid, info in all_procs.items():
            name_low = (info.get("name") or "").lower()
            if pid == my_pid or name_low in HARD_WHITELIST:
                continue
            exe = info.get("exe") or ""
            if exe and fl_dirs:
                try:
                    if str(Path(exe).resolve().parent).casefold() in fl_dirs:
                        continue
                except OSError:
                    pass
            if name_low in gui_set:
                gui_running = True
                matched_procs.append(("gui", info))
            elif name_low in helper_set:
                if pid in svc_pids:
                    continue
                matched_procs.append(("helper", info))

        for role, info in matched_procs:
            pid = info["pid"]
            ct = float(info.get("create_time") or 0.0)
            ports = sorted(listen_map.get(pid, ()))
            is_orphan = role == "helper" and (
                not gui_running or _is_orphan_parent(info, all_procs)
            )
            tag = "孤儿残留（主程序已退）" if is_orphan else "共存运行中"
            ev_bits = []
            if ports:
                ev_bits.append("监听端口 " + ", ".join(map(str, ports[:4])))
            if fam_nics:
                ev_bits.append("关联网卡 " + ", ".join(fam_nics[:2]))
            parent_svc = svc_pids.get(info.get("ppid"))
            if parent_svc:
                ev_bits.append(f"由服务 {parent_svc} 托管（建议先停用对应服务）")
            items.append(
                dict(
                    kind="process",
                    key=f"proc:{pid}:{int(ct * 1000)}",
                    family=fam["label"],
                    name=info.get("name") or "",
                    pid=pid,
                    create_time=ct,
                    exe=info.get("exe") or "",
                    tag=tag,
                    orphan=is_orphan,
                    ports=ports,
                    nics=fam_nics,
                    evidence=" · ".join(ev_bits) or "后台运行",
                    requires_admin=False,
                )
            )

        for svc_low in svc_set:
            if svc_low in running_svcs and svc_low not in seen_svcs:
                seen_svcs.add(svc_low)
                sinfo = running_svcs[svc_low]
                spid = int(sinfo.get("pid") or 0)
                ports = sorted(listen_map.get(spid, ())) if spid else []
                ev_bits = []
                if ports:
                    ev_bits.append("监听端口 " + ", ".join(map(str, ports[:4])))
                if fam_nics:
                    ev_bits.append("关联网卡 " + ", ".join(fam_nics[:2]))
                items.append(
                    dict(
                        kind="service",
                        key=f"svc:{sinfo.get('name') or svc_low}",
                        family=fam["label"],
                        name=sinfo.get("name") or svc_low,
                        service_name=sinfo.get("name") or svc_low,
                        pid=spid,
                        create_time=0.0,
                        exe=sinfo.get("binpath") or "",
                        tag="后台服务（需 UAC 临时停止）",
                        orphan=not gui_running,
                        ports=ports,
                        nics=fam_nics,
                        evidence=" · ".join(ev_bits) or "系统服务运行中（本次停止不改开机自启）",
                        requires_admin=True,
                    )
                )

    items.sort(key=lambda x: (0 if x["orphan"] else 1, 0 if x["kind"] == "process" else 1, x["name"].lower()))
    return items


def diagnose():
    items = discover()
    auto_svcs, auto_tasks = discover_autostart()
    if not items and not auto_svcs and not auto_tasks:
        return DiagnosisItem(
            ID,
            TITLE,
            Status.OK,
            "未发现其他代理 / VPN / 加速器的冲突进程、后台服务或自启任务",
            [Evidence("扫描范围", "代理 / VPN / 加速器白名单家族（已自动排除系统核心与当前 FlClash）")],
        )
    orphans = [x for x in items if x["orphan"]]
    svcs = [x for x in items if x["kind"] == "service"]
    ev = [
        Evidence(
            f"{x['tag']} · {x['name']}",
            f"{x['family']} · PID {x['pid']} · {x['evidence']}"
            if x["pid"]
            else f"{x['family']} · {x['evidence']}",
        )
        for x in items[:10]
    ]
    for s in auto_svcs:
        ev.append(
            Evidence(
                f"自启服务 · {s['name']}",
                f"{s['family']} · 启动类型 {s['start_type']} · {'运行中' if s['was_running'] else '已停止'}（可安全停用并还原）",
            )
        )
    for t in auto_tasks:
        ev.append(
            Evidence(
                f"开机计划任务 · {t['name']}",
                "已启用（可安全禁用并还原，不卸载）",
            )
        )
    actions = []
    if items:
        actions.append(CLEAN)
    if auto_svcs or auto_tasks:
        actions.append(
            RepairAction(
                DISABLE_AUTO.key,
                DISABLE_AUTO.title,
                requires_admin=bool(auto_svcs),
            )
        )
    summary = (
        f"检测到 {len(items)} 项冲突进程/服务（含 {len(orphans)} 项孤儿残留、{len(svcs)} 项运行中服务）"
        + (f"及 {len(auto_tasks)} 项开机自启任务" if auto_tasks else "")
        + "，可按需清理或可逆停用"
    )
    return DiagnosisItem(
        ID,
        TITLE,
        Status.WARN,
        summary,
        ev,
        actions,
        candidates=items,
    )


def _close_windows(pid):
    def send(hwnd, _):
        try:
            if win32process.GetWindowThreadProcessId(hwnd)[1] == pid:
                win32gui.PostMessage(hwnd, 0x0010, 0, 0)
        except Exception:
            pass

    try:
        win32gui.EnumWindows(send, None)
    except Exception:
        pass


def _stop_one_process(target, allow_force=False, wait_seconds=4.0):
    pid = int(target["pid"])
    expected_ct = float(target["create_time"])
    expected_exe = str(target.get("exe") or "").casefold()
    expected_name = str(target.get("name") or "").lower()
    if pid == os.getpid() or expected_name in HARD_WHITELIST:
        return False, f"{target['name']} 在保护白名单内，已拒绝操作"
    try:
        proc = psutil.Process(pid)
        if abs(proc.create_time() - expected_ct) > 0.1:
            return False, f"{target['name']} (PID {pid}) 启动时间已变（防 PID 复用），已跳过"
        cur_name = (proc.name() or "").lower()
        if cur_name != expected_name or cur_name in HARD_WHITELIST:
            return False, f"PID {pid} 进程名已变化，已跳过"
        if expected_exe:
            try:
                cur_exe = (proc.exe() or "").casefold()
                if cur_exe and cur_exe != expected_exe:
                    return False, f"{target['name']} (PID {pid}) 路径已变化，已跳过"
            except (psutil.Error, OSError):
                pass
    except psutil.NoSuchProcess:
        return True, f"{target['name']} (PID {pid}) 已自行退出"
    except (psutil.Error, OSError) as exc:
        return False, f"{target['name']} (PID {pid}) 无权限核验：{type(exc).__name__}"

    _close_windows(pid)
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if not proc.is_running():
            return True, f"{target['name']} (PID {pid}) 已优雅退出"
        time.sleep(0.2)

    if not allow_force:
        return False, f"{target['name']} (PID {pid}) 优雅关闭超时，未强制结束"

    try:
        proc.terminate()
        try:
            proc.wait(timeout=2.0)
            return True, f"{target['name']} (PID {pid}) 已结束（terminate）"
        except psutil.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2.0)
            return True, f"{target['name']} (PID {pid}) 已强制结束"
    except psutil.NoSuchProcess:
        return True, f"{target['name']} (PID {pid}) 已退出"
    except (psutil.Error, OSError):
        return False, f"{target['name']} (PID {pid}) 结束失败（可能需要管理员权限）"


def undo(effect):
    if effect.get("kind") != "conflict_autostart":
        raise Blocked("未知回滚类型")
    for s in effect.get("services") or ():
        elevated.set_service_startup(
            s["name"],
            s.get("start_type") or "Manual",
            start=bool(s.get("was_running")),
        )
    for t in effect.get("tasks") or ():
        if t.get("enabled"):
            _set_task_enabled(t["name"], True)


def plan(options):
    action_key = str(options.get("action") or CLEAN.key)
    if action_key == DISABLE_AUTO.key:
        auto_svcs, auto_tasks = discover_autostart()
        if options.get("tasks_only"):
            auto_svcs = []
        if not auto_svcs and not auto_tasks:
            raise Blocked("当前没有可停用的冲突自启服务或计划任务")
        act = RepairAction(
            DISABLE_AUTO.key,
            DISABLE_AUTO.title,
            requires_admin=bool(auto_svcs),
        )
        diffs = []
        for s in auto_svcs:
            diffs.append(
                DiffLine(
                    f"Windows 服务 · {s['name']}",
                    0,
                    f"{s['start_type']} / {'运行中' if s['was_running'] else '已停止'}",
                    "Manual / 已停止（不卸载，支持回滚）",
                )
            )
        for t in auto_tasks:
            diffs.append(
                DiffLine(
                    f"计划任务 · \\{t['name']}",
                    0,
                    "已启用",
                    "已禁用（不删除，支持回滚）",
                )
            )
        effect = dict(
            kind="conflict_autostart",
            services=auto_svcs,
            tasks=auto_tasks,
        )

        def execute_auto(e):
            log_lines = ["开始可逆停用冲突自启服务与计划任务"]
            for s in e.get("services") or ():
                elevated.set_service_startup(s["name"], "Manual", stop=True)
                log_lines.append(
                    f"服务 {s['name']} 已停止并由 {s['start_type']} 改为 Manual（可回滚）"
                )
            for t in e.get("tasks") or ():
                _set_task_enabled(t["name"], False)
                log_lines.append(f"计划任务 {t['name']} 已禁用（可回滚）")
            _append_log(log_lines)

        def verify_auto():
            now_svcs, now_tasks = discover_autostart()
            rem_s = [s["name"] for s in now_svcs if s["name"] in {x["name"] for x in auto_svcs}]
            rem_t = [t["name"] for t in now_tasks if t["name"] in {x["name"] for x in auto_tasks}]
            if not rem_s and not rem_t:
                return VerifyResult(
                    Status.OK,
                    "已安全停用冲突自启服务/任务并保存原启动状态，支持一键回滚",
                )
            return VerifyResult(
                Status.UNVERIFIED,
                f"部分项目仍处于活动状态（服务：{rem_s or '无'} / 任务：{rem_t or '无'}）",
            )

        summary = (
            "停止冲突后台服务并将启动类型改为 Manual、禁用开机计划任务。"
            "不卸载软件，已记录原启动类型与任务状态，可随时在「修复记录与回滚」一键还原。"
        )
        return Operation(
            summary, act, diffs, [], verify_auto, effect=effect, execute=execute_auto, undo=undo
        )

    choose({"action": action_key}, [CLEAN])
    selected_keys = list(options.get("selected") or [])
    allow_force = bool(options.get("allow_force"))
    if not selected_keys:
        raise Blocked("请至少勾选一项要清理的冲突进程或服务（默认全不勾选）")
    current = {x["key"]: x for x in discover()}
    chosen = [current[k] for k in selected_keys if k in current]
    if not chosen:
        raise Blocked("勾选目标已变化或已退出，请重新诊断")

    needs_admin = any(x["kind"] == "service" for x in chosen)
    act = RepairAction(
        "cleanup",
        "执行勾选清理（不可撤销）",
        requires_admin=needs_admin,
    )
    diffs = []
    for x in chosen:
        if x["kind"] == "service":
            diffs.append(
                DiffLine(
                    f"Windows 服务 · {x['name']}",
                    0,
                    "运行中",
                    "经 UAC 临时停止（不改自启、不卸载）",
                )
            )
        else:
            mode = "优雅关闭（超时后强制结束）" if allow_force else "仅优雅关闭（不强制结束）"
            diffs.append(
                DiffLine(
                    f"{x['name']} (PID {x['pid']})",
                    0,
                    f"{x['tag']} · {x['evidence']}",
                    mode,
                )
            )

    results = []

    def execute_all():
        log_lines = [f"开始清理 {len(chosen)} 项冲突网络进程/服务（allow_force={allow_force}）"]
        for x in chosen:
            if x["kind"] == "service":
                try:
                    elevated.stop_service(x["service_name"])
                    msg = f"服务 {x['service_name']} 已临时停止"
                    results.append((True, msg))
                except Blocked as exc:
                    msg = f"服务 {x['service_name']} 未停止：{exc}"
                    results.append((False, msg))
            else:
                ok, msg = _stop_one_process(x, allow_force=allow_force)
                results.append((ok, msg))
            log_lines.append(results[-1][1])
        _append_log(log_lines)

    def verify():
        ok_n = sum(1 for ok, _ in results if ok)
        fail_n = len(results) - ok_n
        ev = tuple(Evidence("执行明细", m) for _, m in results)
        if fail_n == 0:
            return VerifyResult(
                Status.OK, f"已完成 {ok_n} 项清理并记入脱敏日志（不可撤销）", evidence=ev
            )
        return VerifyResult(
            Status.WARN,
            f"成功 {ok_n} 项、未完成 {fail_n} 项（详见操作日志）",
            evidence=ev,
        )

    summary = (
        f"将清理 {len(chosen)} 项已勾选目标。"
        "注意：结束进程 / 停止服务不可撤销，未保存数据可能丢失；服务仅本次临时停止，不修改开机自启。"
    )
    return Operation(summary, act, diffs, [], verify, immediate=execute_all)

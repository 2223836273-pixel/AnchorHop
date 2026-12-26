"""Fixed UAC verbs only. Route leases expire even if the UI disappears."""

import base64, ipaddress, re, subprocess, time
import win32event, win32process, win32api
from win32com.shell import shell, shellcon
from . import win_proxy as wp, win_routes as wr
from .models import Blocked


def _launch(exe, args, wait=True):
    if exe not in (
        wp.SYSTEM / "CheckNetIsolation.exe",
        wp.SYSTEM / "WindowsPowerShell/v1.0/powershell.exe",
    ):
        raise Blocked("不支持的提权目标")
    proc = shell.ShellExecuteEx(
        fMask=shellcon.SEE_MASK_NOCLOSEPROCESS,
        lpVerb="runas",
        lpFile=str(exe),
        lpParameters=subprocess.list2cmdline(args),
        lpDirectory=str(wp.SYSTEM),
        nShow=0,
    )["hProcess"]
    try:
        if wait:
            win32event.WaitForSingleObject(proc, win32event.INFINITE)
            if win32process.GetExitCodeProcess(proc):
                raise Blocked("管理员操作未完成")
    finally:
        win32api.CloseHandle(proc)


def store(remove=False):
    if wp.exempt() != remove:
        raise Blocked("回环权限已变化，未操作")
    _launch(
        wp.SYSTEM / "CheckNetIsolation.exe",
        ["LoopbackExempt", "-d" if remove else "-a", "-n=" + wp.PFN],
    )


STOPPABLE_SERVICES = frozenset(
    {
        "clash_verge_service",
        "clash-verge-service",
        "nyanpasu-service",
        "clash-core-service",
        "mihomo-party-service",
        "sing-box",
        "uuservice",
        "leigodservice",
        "qiyouservice",
        "xunyouservice",
        "tailscale",
        "wireguardmanager",
        "zerotieroneservice",
    }
)
ALLOWED_START_TYPES = frozenset({"Automatic", "Manual", "Disabled"})
NIC_POWER_KEYWORDS = frozenset({"*EEE", "EnableGreenEthernet", "PowerSavingMode"})


def _run_ps_admin(script):
    _launch(
        wp.SYSTEM / "WindowsPowerShell/v1.0/powershell.exe",
        [
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            base64.b64encode(script.encode("utf-16le")).decode(),
        ],
        True,
    )


def stop_service(name):
    """Temporarily stop a single whitelisted conflicting network service via UAC.

    Never modifies startup type, never uninstalls, never stops FlClashHelperService.
    """
    key = str(name or "").strip()
    if key.lower() not in STOPPABLE_SERVICES:
        raise Blocked("该服务不在允许临时停止的白名单内")
    script = (
        "$ErrorActionPreference='Stop'; "
        f"$s=Get-Service -Name '{key}' -ErrorAction Stop; "
        "if($s.Status -ne 'Stopped'){ Stop-Service -Name $s.Name -Force -ErrorAction Stop }"
    )
    _run_ps_admin(script)


def set_service_startup(name, startup_type, stop=False, start=False):
    """Reversibly update StartupType and optionally stop/start a whitelisted service via UAC."""
    key = str(name or "").strip()
    if key.lower() not in STOPPABLE_SERVICES:
        raise Blocked("该服务不在允许调整启动类型的白名单内")
    st = str(startup_type or "").strip()
    if st not in ALLOWED_START_TYPES:
        raise Blocked("不支持的服务启动类型")
    parts = [
        "$ErrorActionPreference='Stop'",
        f"$s=Get-Service -Name '{key}' -ErrorAction Stop",
        f"Set-Service -Name $s.Name -StartupType {st} -ErrorAction Stop",
    ]
    if stop:
        parts.append(
            "if($s.Status -ne 'Stopped'){ Stop-Service -Name $s.Name -Force -ErrorAction Stop }"
        )
    elif start:
        parts.append(
            "if($s.Status -ne 'Running'){ Start-Service -Name $s.Name -ErrorAction Stop }"
        )
    _run_ps_admin("; ".join(parts))


def set_dynamic_port_tcp(start, num):
    """Set Windows IPv4 TCP dynamic port range via UAC with strict bounds validation."""
    s = int(start)
    n = int(num)
    if not (1024 <= s <= 50000 and 1024 <= n <= 55000 and s + n <= 65535):
        raise Blocked("动态端口范围超出安全阈值")
    script = (
        "$ErrorActionPreference='Stop'; "
        f"& netsh int ipv4 set dynamicport tcp start={s} num={n}; "
        "if($LASTEXITCODE -ne 0){ exit $LASTEXITCODE }"
    )
    _run_ps_admin(script)


def set_nic_power_saving(adapter_name, prop_values):
    """Reversibly update whitelisted NIC power-saving RegistryValues via UAC."""
    name = str(adapter_name or "").strip()
    if not name or any(ch in name for ch in ("'", '"', "`", "$", ";", "\n", "\r")):
        raise Blocked("网卡名称包含不支持的字符")
    if not isinstance(prop_values, dict) or not prop_values:
        raise Blocked("缺少可修改的网卡节能项")
    cmds = ["$ErrorActionPreference='Stop'"]
    for kw, val in prop_values.items():
        k = str(kw or "").strip()
        v = str(val or "").strip()
        if k not in NIC_POWER_KEYWORDS or not re.fullmatch(r"[0-9A-Za-z_-]{1,16}", v):
            raise Blocked("包含不在白名单内的网卡节能属性或非法值")
        cmds.append(
            f"Set-NetAdapterAdvancedProperty -Name '{name}' -RegistryKeyword '{k}' "
            f"-RegistryValue '{v}' -ErrorAction Stop"
        )
    _run_ps_admin("; ".join(cmds))


def _event(e):
    if not re.fullmatch("[a-f0-9]{32}", e["lease"]):
        raise Blocked("无效租约")
    return "Local\\AnchorHop-" + e["lease"]


def cancel(e):
    try:
        h = win32event.OpenEvent(2, False, _event(e))
    except win32api.error:
        if any(r.prefix == e["prefix"] and r.luid == e["luid"] for r in wr.routes()):
            raise Blocked("租约已释放，等待系统过期，不删除未知路由")
        return
    try:
        win32event.SetEvent(h)
    finally:
        win32api.CloseHandle(h)
    for _ in range(40):
        if not any(
            r.prefix == e["prefix"] and r.luid == e["luid"] for r in wr.routes()
        ):
            return
        time.sleep(0.2)
    raise Blocked("等待临时路由过期，请复查")


def lease(e):
    net = ipaddress.IPv4Network(e["prefix"])
    idx = int(e["index"])
    luid = int(e["luid"])
    hop = ipaddress.IPv4Address(e["hop"])
    if (
        net.prefixlen != 32
        or wr.interface(idx)[1] != luid
        or any(r.prefix == str(net) for r in wr.routes())
    ):
        raise Blocked("接口或路由已变化")
    # Retain the live CIM object; never issue a broad remove by prefix.
    script = r"""
$ErrorActionPreference='Stop'
$i=INDEXVAL
$p='NETVAL'
function IsUp { $a=Get-NetAdapter -IncludeHidden -InterfaceIndex $i; return ($a.Status -eq 'Up' -and [uint64]$a.NetLuid -eq [uint64]'LUIDVAL') }
if(!(IsUp) -or (Get-NetRoute -AddressFamily IPv4 | Where-Object DestinationPrefix -eq $p)){exit 2}
$event=[Threading.EventWaitHandle]::new($false,[Threading.EventResetMode]::ManualReset,'EVENTVAL')
$ttl=[TimeSpan]::FromMinutes(5)
$r=New-NetRoute -DestinationPrefix $p -InterfaceIndex $i -NextHop 'HOPVAL' -RouteMetric 431 -PolicyStore ActiveStore -ValidLifetime $ttl -PreferredLifetime $ttl
try {
 for($n=0;$n -lt 140;$n++){
  if($event.WaitOne(2000) -or !(IsUp)){break}
 }
} finally {
 $now=Get-NetRoute -PolicyStore ActiveStore -DestinationPrefix $p -InterfaceIndex $i -ErrorAction SilentlyContinue
 if($now -and $now.Count -le 1 -and $now.InstanceID -eq $r.InstanceID -and $now.RouteMetric -eq 431 -and $now.NextHop -eq 'HOPVAL' -and $now.ValidLifetime.TotalSeconds -le 300 -and (Get-NetAdapter -IncludeHidden -InterfaceIndex $i).NetLuid -eq [uint64]'LUIDVAL'){
  $r | Remove-NetRoute -Confirm:$false
 }
}
"""
    for key, val in [
        ("INDEX", idx),
        ("NET", net),
        ("HOP", hop),
        ("LUID", luid),
        ("EVENT", _event(e)),
    ]:
        script = script.replace(key + "VAL", str(val))
    _launch(
        wp.SYSTEM / "WindowsPowerShell/v1.0/powershell.exe",
        [
            "-NoProfile",
            "-NonInteractive",
            "-EncodedCommand",
            base64.b64encode(script.encode("utf-16le")).decode(),
        ],
        False,
    )
    for _ in range(60):
        time.sleep(0.25)
        if any(
            r.prefix == e["prefix"] and r.luid == luid and r.metric == 431
            for r in wr.routes()
        ):
            return
    raise Blocked("未确认临时路由建立，若已建立将在五分钟内过期")

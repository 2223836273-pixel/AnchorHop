"""Pure TUN diagnostics. Only explicit, corroborated samples qualify for leases."""

from ipaddress import IPv4Address, IPv4Network
import socket, psutil, uuid, json, subprocess
from .. import control, live, net as core_net
from . import listeners as ls, win_routes as wr, win_proxy as wp, elevated, transaction as tx
from .registry import Operation, choose
from .models import (
    Blocked,
    Status,
    DiagnosisItem,
    Evidence,
    RepairAction,
    VerifyResult,
    DiffLine,
)

ID = "tun_network"
TITLE = "纯 TUN 网络"
HOST = "www.microsoft.com"
PROXY_PROBES = (
    "https://www.gstatic.com/generate_204",
    "https://cp.cloudflare.com/generate_204",
)
LEASE = RepairAction("lease", "临时修复已核实样本 /32（最长五分钟）", True)
FIX = RepairAction("exclude", "移除与地址池完全相同的排除项")
BYPASS = RepairAction("bypass", "关闭 FlClash 绕过私有路由（源头修复缺口）")
GUIDE = RepairAction("rebuild", "手动重建 TUN（可能短暂断网）")


def preferences(change):
    path, b, top, settings, opts = control.read_pref()
    if not b:
        raise Blocked("缺少客户端偏好")
    change(settings, opts)
    top["flutter.config"] = json.dumps(settings, ensure_ascii=False)
    return tx.Edit(path, b, json.dumps(top, ensure_ascii=False).encode())


def closed():
    if control.is_open():
        raise Blocked("请先正常退出 FlClash（含托盘），不会强制结束")


def rollback_guard(key):
    r = next(r for r in tx.records() if r["view"]["entry_id"] == key)
    if tx.details(r)["files"]:
        closed()


def discover():
    cfg = ls.config()
    try:
        _, _, _, settings, opts = control.read_pref()
    except Exception:
        settings, opts = {}, {}
    dns = {}
    try:
        info = live.source_info()
        if info:
            dns.update(live.profile_data(info[0]).get("dns") or {})
    except Exception:
        pass
    for src in (opts, cfg):
        if isinstance(src, dict):
            dns.update(src.get("dns") or {})
    tun = {**(opts.get("tun") or {}), **(cfg.get("tun") or {})}
    name = tun.get("device")
    names = {name.casefold()} if name else {"mihomo", "flclash", "clash"}
    adapters = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    interfaces = []
    indices = set()
    try:
        indices.update(r.index for r in wr.routes())
    except OSError:
        pass
    try:
        indices.update(i for i, _ in socket.if_nameindex())
    except OSError:
        pass
    for i in indices:
        try:
            alias, luid = wr.interface(i)
        except OSError:
            continue
        if alias.casefold() not in names or alias not in stats or not stats[alias].isup:
            continue
        addresses = [
            a.address for a in adapters.get(alias, []) if a.family == socket.AF_INET
        ]
        if addresses:
            interfaces.append((i, luid, addresses))
    iface = interfaces[0] if len(interfaces) == 1 else None
    configured = dns.get("fake-ip-range")
    try:
        configured = IPv4Network(str(configured).strip(), False) if configured else None
    except (ValueError, TypeError):
        configured = None
    pool = configured if dns.get("enhanced-mode") == "fake-ip" else None
    host, ip = HOST, None
    active_dns = cfg.get("dns") or {}
    if (
        iface
        and active_dns.get("enable") is not False
        and active_dns.get("enhanced-mode") in (None, "fake-ip")
    ):
        observed = observe(iface[2], configured)
        if observed:
            pool, host, ip = observed
    return dict(
        interface=iface,
        pool=pool,
        configured=configured,
        host=host,
        sample_ip=ip,
        tun=tun,
        dns=dns,
        bypass=settings.get("networkProps", {}).get("bypassPrivateRoute"),
        active=bool((cfg.get("tun") or {}).get("enable")),
        runtime=ip is not None,
    )


def observe(addresses, configured):
    """Require a DNS hit. Never infer an arbitrary public /8 from a NIC."""
    candidates = []
    if configured and 8 <= configured.prefixlen <= 30:
        candidates.append(configured)
    for net in (IPv4Network("28.0.0.0/8"), IPv4Network("198.18.0.0/15")):
        if any(IPv4Address(a) in net for a in addresses) and net not in candidates:
            candidates.append(net)
    if not candidates:
        return None
    for host in (HOST, "www.github.com", "www.cloudflare.com"):
        try:
            answers = socket.getaddrinfo(host, 443, socket.AF_INET)
        except OSError:
            continue
        for net in candidates:
            for *_, endpoint in answers:
                ip = IPv4Address(endpoint[0])
                if (
                    ip in net
                    and str(ip) not in addresses
                    and ip not in (net.network_address, net.broadcast_address)
                    and not (ip.is_loopback or ip.is_link_local or ip.is_multicast)
                ):
                    return net, host, str(ip)
    return None


def stalled(pool):
    hits = []
    try:
        conns = psutil.net_connections("tcp4")
    except (psutil.Error, OSError):
        return ["无权限读取系统连接"]
    for c in conns:
        if (
            c.status != psutil.CONN_SYN_SENT
            or not c.raddr
            or IPv4Address(c.raddr.ip) not in pool
        ):
            continue
        try:
            name = psutil.Process(c.pid).name() if c.pid else "未知"
        except psutil.Error:
            name = "未知"
        hits.append(f"{name} (PID {c.pid})")
    return hits


def paths(host=HOST):
    try:
        choices = ls.candidates()
    except (psutil.Error, OSError):
        choices = []
    proxy_ok = None
    proxy_note = "未确认唯一代理"
    if len(choices) == 1:
        port = choices[0]["port"]
        proxy_ok = False
        for target in PROXY_PROBES:
            try:
                ok, msg = ls.probe(port, target)
            except Exception:
                ok, msg = False, "代理探活异常"
            proxy_note = msg
            if ok:
                proxy_ok = True
                break
    return (
        ls.tcp(443, "1.1.1.1"),
        ls.tcp(443, host),
        proxy_ok,
        proxy_note,
    )


def classify(missing, wrong, real, domain, proxy, stalled_hits=()):
    if wrong:
        return Status.ERROR, "假 IP 最佳路由落在其他接口"
    real_stalled = [h for h in stalled_hits if h != "无权限读取系统连接"]
    if missing and real_stalled:
        return Status.ERROR, "假 IP 池存在路由缺口，且检测到应用连接卡在 SYN_SENT"
    if missing:
        return Status.WARN, "地址池覆盖有缺口，请核对排除项或绕过私有路由"
    if not domain and proxy:
        return Status.WARN, "代理可达，疑似 TUN 转发或 DNS 异常"
    if real and proxy is False:
        return Status.WARN, "基础网络可达，检查代理监听、节点与出站策略"
    if not real or not domain or proxy is None:
        return Status.UNVERIFIED, "三路探活未全部确认"
    return Status.OK, "路由与三路探活正常"


def exclusions(d):
    raw = (d.get("tun") or {}).get("route-exclude-address") or []
    if not isinstance(raw, (list, tuple)):
        return []
    out = []
    for v in raw:
        s = str(v or "").strip()
        if not s or ":" in s:
            continue
        try:
            out.append(IPv4Network(s, False))
        except ValueError:
            continue
    return out


def dead_tunnels():
    """Read-only P2 check: detect Up virtual adapters sending packets with 0 received bytes."""
    found = []
    try:
        stats = psutil.net_if_stats()
        io = psutil.net_io_counters(pernic=True)
    except (psutil.Error, OSError):
        return found
    hints = tuple(core_net.TUNNEL_HINTS) + ("flclash", "uu")
    for name, st in stats.items():
        if not st.isup:
            continue
        low = name.casefold()
        if not any(h in low for h in hints):
            continue
        c = io.get(name)
        if c and c.bytes_recv == 0 and c.bytes_sent > 0:
            found.append(f"{name}（发 {c.bytes_sent}B / 收 0B）")
    return found


def port_exhaustion_24h():
    """Read-only P2 check: query Windows System log for Event ID 4227 / 4266 in last 24h."""
    wevt = wp.SYSTEM / "wevtutil.exe"
    if not wevt.is_file():
        return None
    query = (
        "*[System[(EventID=4227 or EventID=4266) "
        "and TimeCreated[timediff(@SystemTime) <= 86400000]]]"
    )
    try:
        out = subprocess.check_output(
            [str(wevt), "qe", "System", f"/q:{query}", "/c:5", "/f:text"],
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stderr=subprocess.DEVNULL,
        ).decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    count = sum(1 for line in out.splitlines() if line.strip().startswith("Event["))
    return count


def diagnose():
    d = discover()
    iface = d["interface"]
    pool = d["pool"]
    if not iface:
        return DiagnosisItem(
            ID, TITLE, Status.WARN, "未确认唯一已启用的 TUN 接口，请核对设备名称"
        )
    idx, luid, addresses = iface
    ev = [Evidence("TUN 接口", f"#{idx} LUID {luid} · {len(addresses)} 个 IPv4 地址")]
    if not pool:
        return DiagnosisItem(
            ID, TITLE, Status.UNVERIFIED, "未确认 Fake-IP 池，禁止猜测网段", ev
        )
    try:
        table = wr.routes()
        gaps = wr.gaps(pool, table, idx, wr.best)
    except OSError:
        return DiagnosisItem(
            ID, TITLE, Status.UNVERIFIED, "读取 Windows IPv4 路由表失败，请重试", ev
        )
    ip = d["sample_ip"]
    try:
        route = wr.best(ip) if ip else None
    except OSError:
        route = None
    wrong = bool(route and route.index != idx)
    if ip and pool != d["configured"]:
        ev.append(Evidence("运行时样本", f"配置 {d['configured']} · 实测采用 {pool}"))
    hits = stalled(pool)
    dead_nics = dead_tunnels()
    port_alerts = port_exhaustion_24h()
    raw_checks = paths(d["host"])
    checks = raw_checks[:3]
    proxy_note = raw_checks[3] if len(raw_checks) > 3 else ""
    status, msg = classify(gaps, wrong, *checks, stalled_hits=hits)
    if status == Status.OK and any("flclash" in x.casefold() for x in dead_nics):
        status, msg = Status.WARN, "检测到 FlClash 虚拟网卡只发不收，疑似死隧道"
    if status == Status.OK and (not ip or not d["active"] or not d["runtime"]):
        status, msg = Status.UNVERIFIED, "候选配置或样本未获运行时证实"
    ev.extend(
        [
            Evidence(
                "地址池覆盖", f"{pool} · {len(gaps)} 个缺口 " + ", ".join(gaps[:4])
            ),
            Evidence(
                "最佳路由",
                f"{ip} → {'错误接口' if wrong else 'TUN'} #{route.index} · {route.hop}"
                if route
                else "无样本",
            ),
            Evidence("等待连接", ", ".join(hits[:8]) or "未观察到"),
            Evidence(
                "直连 / 域名 / 代理",
                f"{checks}" + (f" · 代理探针 {proxy_note}" if proxy_note else ""),
            ),
            Evidence(
                "排除项 / 绕过私网",
                f"{sum(n.overlaps(pool) for n in exclusions(d))} 项重叠 / {d['bypass']}",
            ),
            Evidence(
                "虚拟网卡死隧道（只发不收）",
                "疑似异常：" + ", ".join(dead_nics[:4])
                if dead_nics
                else "正常（活跃虚拟网卡均有收发）",
            ),
            Evidence(
                "动态端口告警（24h）",
                f"最近 24 小时出现 {port_alerts} 条 4227/4266 端口耗尽告警"
                if isinstance(port_alerts, int) and port_alerts > 0
                else "最近 24 小时无 4227/4266 告警"
                if port_alerts == 0
                else "未获取（日志权限受限）",
            ),
            Evidence(
                "辅助信息",
                f"MTU {d['tun'].get('mtu')} · DNS {d['dns'].get('enable')} · {d['tun'].get('stack')}",
            ),
        ]
    )
    actions = [GUIDE] if gaps or wrong else []
    if (gaps or wrong) and d.get("bypass") is True:
        actions.insert(0, BYPASS)
    if pool in exclusions(d) and d["runtime"] and d["active"]:
        actions.insert(0, FIX)
    if (
        wrong
        and d["runtime"]
        and d["active"]
        and not any(pool.overlaps(n) for n in exclusions(d))
    ):
        actions.append(LEASE)
    return DiagnosisItem(ID, TITLE, status, msg, ev, actions)


def route_data():
    d = discover()
    pool = d["pool"]
    if not (
        pool
        and d["active"]
        and d["runtime"]
        and d["interface"]
        and pool.prefixlen >= 8
        and pool.prefixlen <= 30
    ):
        raise Blocked("无法核实运行时地址池与接口")
    idx, luid, addresses = d["interface"]
    ip = d["sample_ip"]
    if (
        not ip
        or ip in addresses
        or wr.best(ip).index == idx
        or any(IPv4Address(ip) in n for n in exclusions(d))
        or d["tun"].get("route-exclude-address-set")
    ):
        raise Blocked("样本无故障或存在主动排除")
    hops = {r.hop for r in wr.routes(idx) if r.luid == luid and r.hop != "0.0.0.0"}
    if len(hops) != 1:
        raise Blocked("无法确认唯一 TUN 下一跳")
    return dict(
        prefix=ip + "/32",
        index=idx,
        luid=luid,
        hop=hops.pop(),
        host=d.get("host", HOST),
    )


def undo(effect):
    elevated.cancel(effect)


def plan(options):
    action = choose(options, [GUIDE, FIX, BYPASS, LEASE])
    if action == GUIDE:
        return Operation(
            "请在客户端手动关闭再开启 TUN，随后重新诊断",
            GUIDE,
            [],
            [],
            lambda: VerifyResult(Status.UNVERIFIED, "等待手动重建后复测"),
            immediate=lambda: None,
        )
    if action == BYPASS:
        d = discover()
        if d.get("bypass") is not True:
            raise Blocked("绕过私有路由当前未开启，无需修改")

        def change_bypass(settings, opts):
            np = settings.setdefault("networkProps", {})
            if np.get("bypassPrivateRoute") is not True:
                raise Blocked("绕过私有路由设置已变化")
            np["bypassPrivateRoute"] = False

        edit = preferences(change_bypass)
        return Operation(
            "退出 FlClash 后关闭绕过私有路由，避免分裂路由漏段（内网直连仍由规则兜底）",
            BYPASS,
            [
                DiffLine(
                    "shared_preferences.json",
                    0,
                    "networkProps.bypassPrivateRoute=true",
                    "false",
                )
            ],
            [edit],
            lambda: VerifyResult(
                Status.UNVERIFIED, "已保存并回读，请重新启动 FlClash 并重开 TUN 后复测"
            ),
            closed,
        )
    if action == FIX:
        d = discover()
        pool = d["pool"]
        if not d["runtime"] or not d["active"]:
            raise Blocked("请先在控制器确认运行时地址池")
        if not pool or pool not in exclusions(d):
            raise Blocked("无精确冲突")

        def change(settings, opts):
            opts["tun"]["route-exclude-address"].remove(str(pool))

        edit = preferences(change)
        return Operation(
            "退出客户端后移除精确排除项，请确认并非主动绕过",
            FIX,
            [
                DiffLine(
                    "shared_preferences.json",
                    0,
                    "route-exclude-address " + str(pool),
                    "移除此项",
                )
            ],
            [edit],
            lambda: VerifyResult(Status.UNVERIFIED, "已回读，请启动客户端复测"),
            closed,
        )
    data = route_data()
    effect = dict(data, lease=uuid.uuid4().hex)

    def execute(e):
        if route_data() != data:
            raise Blocked("路由样本已变化")
        elevated.lease(e)
        try:
            if wr.best(data["prefix"].split("/")[0]).luid != data["luid"] or not ls.tcp(
                443, data.get("host", HOST)
            ):
                raise Blocked("复测失败，已请求撤销")
        except Exception:
            undo(e)
            raise

    return Operation(
        "仅添加单个样本路由，断开或五分钟后清理",
        LEASE,
        [DiffLine("ActiveStore", 0, "未覆盖", data["prefix"])],
        [],
        lambda: VerifyResult(Status.OK, "样本最佳路由与域名连接复测通过"),
        effect=effect,
        execute=execute,
        undo=undo,
    )

"""07: Proxy stability, chain failover, DNS hygiene, TUN MTU & optional TCP keep-alive."""

import json
import urllib.parse
import urllib.request

import psutil
import yaml

from ... import control, live
from .. import listeners as ls, transaction as tx, tun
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

ID = "proxy_stability"
TITLE = "代理稳定性与链路校准"
SWITCH_AUTO = RepairAction("switch_auto", "将链式前置切回自动容灾组")
UPGRADE_AUTO = RepairAction("upgrade_auto", "将自动容灾组升级为延迟优选（url-test）")
FIX_DNS = RepairAction("fix_dns", "补齐国内代理域名 DNS 并移除海外引导")
FIX_MTU = RepairAction("fix_mtu", "将 FlClash TUN MTU 校准为 1500")

DOMESTIC_PROXY_DNS = ["223.5.5.5", "119.29.29.29"]
DOMESTIC_DEFAULT_DNS = ["223.5.5.5", "119.29.29.29", "114.114.114.114"]
OVERSEAS_DNS = frozenset({"8.8.8.8", "8.8.4.4", "1.1.1.1", "1.0.0.1"})


def _controller_info():
    _, _, _, _, opts = control.read_pref()
    addr = str((opts or {}).get("external-controller") or "127.0.0.1:9090").strip()
    if addr.startswith(":"):
        addr = "127.0.0.1" + addr
    if "://" not in addr:
        addr = "http://" + addr
    secret = str((opts or {}).get("secret") or "")
    mixed_port = int((opts or {}).get("mixed-port") or 7890)
    return addr.rstrip("/"), secret, mixed_port


def _api_request(method, path, payload=None, timeout=4.0):
    base, secret, _ = _controller_info()
    headers = {"Authorization": f"Bearer {secret}"} if secret else {}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace").strip()
        return json.loads(raw) if raw else {}


def _set_group_proxy(group_name, target_name):
    quoted = urllib.parse.quote(str(group_name), safe="")
    _api_request("PUT", f"/proxies/{quoted}", {"name": str(target_name)})


def _tun_dropouts():
    fl_drop, eth_drop = None, None
    try:
        io = psutil.net_io_counters(pernic=True)
        for name, cnt in io.items():
            low = name.casefold()
            if "flclash" in low:
                fl_drop = int(cnt.dropout)
            elif any(k in low for k in ("以太网", "ethernet", "wi-fi", "wlan")):
                if eth_drop is None or cnt.bytes_sent > 0:
                    eth_drop = int(cnt.dropout)
    except (psutil.Error, OSError):
        pass
    return fl_drop, eth_drop


def discover():
    try:
        _, _, _, settings, opts = control.read_pref()
    except Exception:
        settings, opts = {}, {}
    opts = opts or {}
    dns_cfg = opts.get("dns") or {}
    tun_cfg = opts.get("tun") or {}
    tun_override = opts.get("tun-override") or {}

    live_cfg = ls.config() or {}
    proxy_dns = list(dns_cfg.get("proxy-server-nameserver") or [])
    default_dns = list(dns_cfg.get("default-nameserver") or [])
    has_overseas_default = any(str(x).strip() in OVERSEAS_DNS for x in default_dns)
    mtu_val = tun_cfg.get("mtu")
    override_mtu = tun_override.get("mtu")
    ka_idle = live_cfg.get("keep-alive-idle", opts.get("keep-alive-idle"))
    ka_interval = live_cfg.get("keep-alive-interval", opts.get("keep-alive-interval"))
    ka_disabled = live_cfg.get("disable-keep-alive", opts.get("disable-keep-alive"))

    relay_group = ""
    relay_now = ""
    auto_group = ""
    auto_now = ""
    auto_type = ""
    auto_lazy = None
    pinned_had_timeout = False
    alive_nodes = 0
    timeout_nodes = 0
    total_nodes = 0
    try:
        info_src = live.source_info()
        if info_src:
            yobj = live.profile_data(info_src[0])
            for g in (yobj.get("proxy-groups") or []):
                if isinstance(g, dict) and g.get("type") in ("fallback", "url-test"):
                    auto_type = str(g.get("type") or "")
                    auto_lazy = g.get("lazy")
                    break
    except Exception:
        pass
    try:
        px = (_api_request("GET", "/proxies") or {}).get("proxies") or {}
        names = live.active_names()
        cand_relays = [names.get("relay"), "订阅节点", "订阅中转"]
        for cand in cand_relays:
            if cand and isinstance(px.get(cand), dict) and "all" in px[cand]:
                relay_group = cand
                relay_now = str(px[cand].get("now") or "")
                break
        if relay_group:
            members = px[relay_group].get("all") or []
            for m in members:
                mi = px.get(m)
                if isinstance(mi, dict) and mi.get("type") in ("Fallback", "URLTest"):
                    auto_group = m
                    auto_now = str(mi.get("now") or "")
                    if not auto_type:
                        auto_type = "url-test" if mi.get("type") == "URLTest" else "fallback"
                    break
        if relay_now and isinstance(px.get(relay_now), dict) and "all" not in px[relay_now]:
            hist = px[relay_now].get("history") or []
            pinned_had_timeout = any((h.get("delay") or 0) == 0 for h in hist[-10:])
        for info in px.values():
            if not isinstance(info, dict) or "all" in info:
                continue
            if info.get("type") in ("Direct", "Reject", "RejectDrop", "Pass", "Compatible"):
                continue
            total_nodes += 1
            hist = info.get("history") or []
            if hist:
                if (hist[-1].get("delay") or 0) > 0:
                    alive_nodes += 1
                else:
                    timeout_nodes += 1
    except Exception:
        pass

    fl_drop, eth_drop = _tun_dropouts()
    return dict(
        relay_group=relay_group,
        relay_now=relay_now,
        auto_group=auto_group,
        auto_now=auto_now,
        auto_type=auto_type,
        auto_lazy=auto_lazy,
        pinned_had_timeout=pinned_had_timeout,
        total_nodes=total_nodes,
        alive_nodes=alive_nodes,
        timeout_nodes=timeout_nodes,
        proxy_dns=proxy_dns,
        default_dns=default_dns,
        has_overseas_default=has_overseas_default,
        mtu=mtu_val,
        override_mtu=override_mtu,
        ka_idle=ka_idle,
        ka_interval=ka_interval,
        ka_disabled=ka_disabled,
        fl_dropout=fl_drop,
        eth_dropout=eth_drop,
    )


def diagnose():
    d = discover()
    issues = []
    actions = []

    pinned_single = bool(d["relay_group"] and d["auto_group"] and d["relay_now"] != d["auto_group"])
    if pinned_single:
        note = "单节点锁定（近期曾超时）" if d["pinned_had_timeout"] else "锁定单节点（未走自动容灾组）"
        issues.append(note)
        actions.append(SWITCH_AUTO)

    if d.get("auto_type") == "fallback":
        issues.append("自动容灾组为顺序 Fallback（易锁死首位高延迟节点）")
        actions.append(UPGRADE_AUTO)

    dns_weak = (not d["proxy_dns"]) or d["has_overseas_default"]
    if dns_weak:
        issues.append("代理域名 DNS 链偏弱")
        actions.append(FIX_DNS)

    mtu_high = isinstance(d["mtu"], int) and d["mtu"] > 1500
    if mtu_high:
        issues.append(f"TUN MTU={d['mtu']}")
        actions.append(FIX_MTU)

    ev = [
        Evidence(
            "链式前置策略",
            f"{d['relay_group']} → {d['relay_now']}（自动容灾组：{d['auto_group']} [{d.get('auto_type') or '未知'}] → {d['auto_now'] or '未选'}）"
            if d["relay_group"]
            else "未连接到 FlClash 控制器或无中转组",
        ),
        Evidence(
            "节点实时存活",
            f"共 {d['total_nodes']} 个节点 · 存活 {d['alive_nodes']} / 最近超时 {d['timeout_nodes']}"
            if d["total_nodes"]
            else "未获取到节点列表",
        ),
        Evidence(
            "代理域名 DNS",
            f"proxy-server-nameserver={d['proxy_dns'] or '（空）'} · 引导含海外={d['has_overseas_default']}",
        ),
        Evidence(
            "TUN MTU 与出站丢包",
            f"MTU {d['mtu']}（覆写 {d['override_mtu']}） · FlClash 出站丢包 {d['fl_dropout']} / 物理网卡 {d['eth_dropout']}",
        ),
        Evidence(
            "TCP 保活当前值（只读）",
            f"idle={d['ka_idle']}s / interval={d['ka_interval']}s / disabled={d['ka_disabled']}（仅展示，不改保活）",
        ),
    ]

    status = Status.WARN if issues else Status.OK
    summary = (
        "发现 " + "、".join(issues) + "，可按需一键校准并支持回滚"
        if issues
        else "链式容灾、代理域名 DNS 与 TUN MTU 均处于推荐基线"
    )
    return DiagnosisItem(ID, TITLE, status, summary, ev, actions)


def rollback_guard(key):
    tun.rollback_guard(key)


def undo(effect):
    if effect.get("kind") == "relay_switch":
        _set_group_proxy(effect["group"], effect["before"])
        return
    raise Blocked("未知回滚类型")


def plan(options):
    action = choose(options, [SWITCH_AUTO, UPGRADE_AUTO, FIX_DNS, FIX_MTU])
    d = discover()

    if action == UPGRADE_AUTO:
        info_src = live.source_info()
        if not info_src:
            raise Blocked("未找到当前激活的 FlClash 配置文件")
        ypath = info_src[0]
        raw_bytes = ypath.read_bytes()
        raw_text = raw_bytes.decode("utf-8-sig")
        prefix = "# AnchorHop-5 live\n" if raw_text.startswith("# AnchorHop-5 live") else ""
        yobj = yaml.safe_load(raw_text)
        if not isinstance(yobj, dict):
            raise Blocked("当前配置文件格式异常")
        target_g = next(
            (
                g
                for g in (yobj.get("proxy-groups") or [])
                if isinstance(g, dict) and g.get("type") == "fallback"
            ),
            None,
        )
        if not target_g:
            raise Blocked("当前配置没有需要升级的 Fallback 自动容灾组")
        gname = str(target_g.get("name") or "自动选节点")
        old_desc = f"type=fallback, lazy={target_g.get('lazy')}"
        target_g["type"] = "url-test"
        target_g["tolerance"] = 80
        target_g["lazy"] = True
        new_bytes = (
            prefix + yaml.safe_dump(yobj, allow_unicode=True, sort_keys=False, width=4096)
        ).encode("utf-8")
        edit = tx.Edit(ypath, raw_bytes, new_bytes)
        return Operation(
            f"退出 FlClash 后将「{gname}」从顺序 Fallback 升级为延迟优选 url-test（tolerance=80, lazy=true），避免锁死首位高延迟节点并减少闲时测速（备份可回滚）",
            UPGRADE_AUTO,
            [
                DiffLine(
                    ypath.name,
                    0,
                    f"{gname}: {old_desc}",
                    f"{gname}: type=url-test, tolerance=80, lazy=True",
                )
            ],
            [edit],
            lambda: VerifyResult(
                Status.UNVERIFIED,
                "已保存 url-test 延迟优选配置，请重新启动 FlClash 后在「订阅节点」中选择自动容灾组复测",
            ),
            tun.closed,
        )

    if action == SWITCH_AUTO:
        if not (d["relay_group"] and d["auto_group"]):
            raise Blocked("未检测到可切换的链式前置组与自动容灾组")
        if d["relay_now"] == d["auto_group"]:
            raise Blocked("链式前置已处于自动容灾组，无需切换")
        before = d["relay_now"]
        target = d["auto_group"]
        group = d["relay_group"]
        effect = dict(kind="relay_switch", group=group, before=before, after=target)

        def execute(e):
            _, _, mixed_port = _controller_info()
            _set_group_proxy(e["group"], e["after"])
            passed = 0
            for _ in range(2):
                ok = False
                for probe_url in tun.PROXY_PROBES:
                    try:
                        ok, _ = ls.probe(mixed_port, probe_url)
                    except Exception:
                        ok = False
                    if ok:
                        break
                if ok:
                    passed += 1
            if passed < 2:
                try:
                    _set_group_proxy(e["group"], e["before"])
                except Exception:
                    pass
                raise Blocked("切回自动容灾组后连续代理探活不稳定，已自动回退到原节点")

        def verify():
            now_d = discover()
            if now_d["relay_now"] == target:
                return VerifyResult(
                    Status.OK,
                    f"已将 {group} 切至 {target}（当前出口：{now_d['auto_now'] or '自动'}），代理探活通过，支持一键回滚",
                )
            return VerifyResult(Status.UNVERIFIED, "已提交切换，但控制器回读不一致")

        return Operation(
            f"通过控制器实时将「{group}」切回「{target}」（不重启 FlClash、不断开现有连接，探活失败自动回退）",
            SWITCH_AUTO,
            [DiffLine(f"FlClash 策略组 · {group}", 0, before, target)],
            [],
            verify,
            effect=effect,
            execute=execute,
            undo=undo,
        )

    if action == FIX_DNS:
        diffs = []

        def change_dns(settings, opts):
            dns = opts.setdefault("dns", {})
            old_p = list(dns.get("proxy-server-nameserver") or [])
            old_d = list(dns.get("default-nameserver") or [])
            if not old_p:
                dns["proxy-server-nameserver"] = list(DOMESTIC_PROXY_DNS)
                diffs.append(
                    DiffLine(
                        "shared_preferences.json",
                        0,
                        "dns.proxy-server-nameserver = []",
                        str(DOMESTIC_PROXY_DNS),
                    )
                )
            if any(str(x).strip() in OVERSEAS_DNS for x in old_d):
                cleaned = [x for x in old_d if str(x).strip() not in OVERSEAS_DNS]
                for fallback in DOMESTIC_DEFAULT_DNS:
                    if fallback not in cleaned:
                        cleaned.append(fallback)
                dns["default-nameserver"] = cleaned
                diffs.append(
                    DiffLine(
                        "shared_preferences.json",
                        0,
                        f"dns.default-nameserver = {old_d}",
                        str(cleaned),
                    )
                )
            if not diffs:
                raise Blocked("代理域名 DNS 已处于国内推荐配置，无需修改")

        edit = tun.preferences(change_dns)
        return Operation(
            "退出 FlClash 后补齐国内 proxy-server-nameserver 并移除引导 DNS 中的海外地址（备份可回滚）",
            FIX_DNS,
            diffs,
            [edit],
            lambda: VerifyResult(Status.UNVERIFIED, "已保存并回读，请重新启动 FlClash 后复测"),
            tun.closed,
        )

    if action == FIX_MTU:
        diffs = []

        def change_mtu(settings, opts):
            t = opts.setdefault("tun", {})
            old_mtu = t.get("mtu")
            if not (isinstance(old_mtu, int) and old_mtu > 1500):
                raise Blocked("TUN MTU 当前不大于 1500，无需修改")
            t["mtu"] = 1500
            diffs.append(
                DiffLine("shared_preferences.json", 0, f"tun.mtu = {old_mtu}", "1500")
            )
            ov = opts.get("tun-override")
            if isinstance(ov, dict) and isinstance(ov.get("mtu"), int) and ov["mtu"] > 1500:
                old_ov = ov["mtu"]
                ov["mtu"] = 1500
                diffs.append(
                    DiffLine(
                        "shared_preferences.json",
                        0,
                        f"tun-override.mtu = {old_ov}",
                        "1500",
                    )
                )

        edit = tun.preferences(change_mtu)
        return Operation(
            "退出 FlClash 后将 TUN MTU 从巨帧改为标准 1500，降低出站丢包与重传（备份可回滚）",
            FIX_MTU,
            diffs,
            [edit],
            lambda: VerifyResult(
                Status.UNVERIFIED, "已保存 MTU=1500，请重启 FlClash 并对照观察出站丢包"
            ),
            tun.closed,
        )

    raise Blocked("不支持的操作")

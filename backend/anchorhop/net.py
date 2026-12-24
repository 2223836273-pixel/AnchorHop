import ipaddress
import os
import re
import time
import winreg
from urllib.parse import quote, urlencode, urlsplit

import psutil

from .control import HOME, _request, control_info, read_api
from .core import probe as _core_probe
from .core import probe_detail
from .live import active_names as live_active_names
from .live import source_info
from .repair import ready
from .rules import AUTO_GROUP, RELAY_GROUP, STATIC_NAME, TEST, Problem

probe = _core_probe

TUNNEL_HINTS = (
    "tailscale",
    "wireguard",
    "zerotier",
    "wintun",
    "clash",
    "mihomo",
    "sing-box",
    "nekoray",
    "v2ray",
    "xray",
    "openvpn",
    "warp",
    "cloudflare",
    "easytier",
    "netbird",
    "mullvad",
    "nord",
    "expressvpn",
    "utun",
    "vpn",
    "tunnel",
    "加速器",
)


def _probe_ex(port, target, ip=False):
    if probe is _core_probe:
        return probe_detail(port, target, ip)
    val = probe(port, target, ip)
    return val, ("" if val else "请求失败")


def conflict_tunnels():
    found = []
    try:
        for name, st in psutil.net_if_stats().items():
            if not st.isup:
                continue
            low = name.casefold()
            if "flclash" in low:
                continue
            if any(k in low for k in TUNNEL_HINTS):
                found.append(name)
    except Exception:
        return []
    return found

GROUP = RELAY_GROUP
AUTO = AUTO_GROUP


def _names(home=HOME, catalog=None):
    base = (
        live_active_names()
        if home == HOME
        else {
            "static": STATIC_NAME,
            "relay": GROUP,
            "auto": AUTO,
        }
    )
    if home == HOME:
        from .live import metadata

        roles = metadata().get("roles", {})
        if roles.get("static_chain"):
            return dict(
                base,
                static=roles["static_chain"],
                relay=roles["relay_selector"],
                auto=roles["automatic"],
            )
    if catalog:
        if base["relay"] not in catalog and GROUP in catalog:
            base["relay"] = GROUP
        if base["static"] not in catalog and STATIC_NAME in catalog:
            base["static"] = STATIC_NAME
        if base["auto"] not in catalog and AUTO in catalog:
            base["auto"] = AUTO
    return base


def api(op, name="", value=None, home=HOME, allowed_group=None):
    if not name or name in (".", "..") or len(name) > 512:
        raise Problem("节点名称无效")
    path = "/proxies/" + quote(name, safe="")
    if op == "get":
        return _request(path, home)
    if op in ("delay", "batch"):
        if op == "batch":
            path = "/group/" + quote(name, safe="")
        return _request(
            path + "/delay?" + urlencode(dict(timeout=6000, url=TEST)), home
        )
    target_group = allowed_group or _names(home)["relay"]
    if op == "select" and name in {GROUP, target_group} and value:
        return _request(path, home, method="PUT", payload={"name": value})
    if op == "rule" and name == "rule":
        return _request("/configs", home, method="PATCH", payload={"mode": "rule"})
    raise Problem("不允许该控制器操作")


def switch_main(target, home=HOME):
    from .live import metadata

    meta = metadata() if home == HOME else {}
    roles = meta.get("roles", {})
    main_group = roles.get("main_selector", "")
    if not main_group:
        raise Problem("当前配置不支持一键切换出口模式。")
    info = api("get", main_group, home=home)
    choices = info.get("all") or []
    if not target or target not in choices:
        raise Problem("目标出口模式不在当前配置选项中。")
    try:
        if str(read_api("/configs", home).get("mode", "")).lower() != "rule":
            api("rule", "rule", home=home)
    except Exception:
        pass
    api("select", main_group, target, home=home, allowed_group=main_group)
    for _ in range(3):
        time.sleep(0.18)
        if api("get", main_group, home=home).get("now") == target:
            return target
    raise Problem("回读不一致，请核对 FlClash。")


def resolve_node(catalog, node, auto_name=AUTO):
    seen = set()
    while (
        node
        and node not in seen
        and node.upper()
        not in ("DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE")
    ):
        seen.add(node)
        entry = catalog.get(node, {})
        if (
            "all" not in entry
            and "now" not in entry
            and node not in (AUTO, auto_name)
            and str(entry.get("type", "")).lower()
            not in ("selector", "fallback", "urltest", "loadbalance")
        ):
            return node
        node = entry.get("now")
    return ""


def measure(node):
    catalog = read_api("/proxies", HOME)["proxies"]
    auto_name = _names(HOME, catalog)["auto"]
    actual = resolve_node(catalog, node, auto_name=auto_name)
    if not actual:
        if node in (AUTO, auto_name) or "all" in catalog.get(node, {}):
            return {"members": api("batch", node)}
        raise Problem("没有可测节点。")
    return api("delay", actual)


def state(home=HOME):
    cfg = read_api("/configs", home)
    allp = read_api("/proxies", home)["proxies"]
    names = _names(home, allp)
    group_name = names["relay"]
    static_name = names["static"]
    auto_name = names["auto"]
    g = allp.get(group_name, {})
    node = g.get("now", "")
    actual = resolve_node(allp, node, auto_name=auto_name)
    fixed = static_name if static_name in allp else ""
    info = source_info() if home == HOME else None
    stamp = (info[0].name, info[0].stat().st_mtime_ns) if info else None
    return (
        node,
        actual,
        fixed,
        str(cfg.get("mode", "")).lower(),
        tuple(g.get("all", [])),
        cfg.get("mixed-port"),
        stamp,
    )


def switch(old, target=None, home=HOME):
    try:
        cur = state(home)
        if cur != old:
            raise Problem("当前选择或配置已变化，请重新打开。")
        group_name = _names(home)["relay"]
        if target is None:
            api("rule", "rule", home=home)
        else:
            if not cur[2] or target not in cur[4] or target in ("DIRECT", "REJECT"):
                raise Problem("中转组或节点无效。")
            if api("get", group_name, home=home).get("now") != old[0]:
                raise Problem("中转选择已变化。")
            api("select", group_name, target, home, allowed_group=group_name)
        for i in range(2):
            time.sleep(0.24)
            new = state(home)
            if (
                new[2] != old[2]
                or new[4:] != old[4:]
                or (new[0], new[3]) != (target or old[0], old[3] if target else "rule")
            ):
                raise Problem("回读不一致，请核对 FlClash。")
        return new
    except Problem:
        raise
    except Exception:
        raise Problem("无法确认切换结果，请刷新并核对 FlClash。")


def environment(port, cfg):
    hints = []
    system = False

    def get(root, path, name):
        try:
            with winreg.OpenKey(root, path) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            return None

    path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

    def check(label, v):
        ports = re.findall(
            r"(?:localhost|127\.0\.0\.1|\[::1\]):(\d+)", str(v), re.IGNORECASE
        )
        hints.append(
            label
            + (
                " · 端口冲突"
                if port and any(int(x) != port for x in ports)
                else " · 同端口"
                if ports and port
                else " · 其他代理，需核对"
            )
        )

    if get(winreg.HKEY_CURRENT_USER, path, "ProxyEnable"):
        system = True
        check("系统代理", get(winreg.HKEY_CURRENT_USER, path, "ProxyServer"))
    if get(winreg.HKEY_CURRENT_USER, path, "AutoConfigURL"):
        hints.append("存在 PAC 脚本，检查绕行")
    for name in ["HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"]:
        for label, val in [
            ("进程", os.getenv(name)),
            ("用户", get(winreg.HKEY_CURRENT_USER, "Environment", name)),
            (
                "系统",
                get(
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
                    name,
                ),
            ),
        ]:
            if val:
                if name == "NO_PROXY":
                    hints.append(label + " NO_PROXY · 核对绕过范围")
                else:
                    check(label + " " + name, val)
    tun = (cfg.get("tun") or {}).get("enable")
    if tun:
        tunnels = conflict_tunnels()
        if tunnels:
            hints.append(
                "检测到冲突虚拟网卡（"
                + "、".join(tunnels[:3])
                + "），疑似 FlClash 虚拟网卡（TUN）路由或冲突异常，建议前往「网络急救」排查（支持纯 TUN 修复）"
            )
    if not system and not tun:
        hints.append("系统代理关闭且未确认 TUN 接管，检查应用代理")
    base = "TUN " + ("开" if tun else "未确认开启") + " / 系统代理" + ("开" if system else "关")
    return base + (" · " + "，".join(hints) if hints else "")


def environment_status(port, cfg):
    text = environment(port, cfg)
    mode = str((cfg or {}).get("mode", "")).lower()
    mode_label = {"rule": "规则模式", "global": "全局模式", "direct": "直连模式"}.get(
        mode, f"{mode} 模式" if mode else ""
    )
    if mode and mode != "rule":
        return "异常", f"当前为 {mode_label}，规则分流未生效，请切回规则模式 · {text}"
    warn_tokens = (
        "端口冲突",
        "PAC 脚本",
        "其他代理",
        "未确认 TUN 接管",
        "NO_PROXY",
        "冲突虚拟网卡",
    )
    suffix = f" · {mode_label}" if mode_label else ""
    if any(k in text for k in warn_tokens):
        return "待确认", text + suffix
    return "正常", text + suffix


def active_overview(home=HOME):
    from .live import candidate_exit, metadata

    cfg = read_api("/configs", home)
    allp = read_api("/proxies", home)["proxies"]
    meta = metadata() if home == HOME else {}
    kind = meta.get("kind", "legacy")
    roles = meta.get("roles", {})
    mode = str(cfg.get("mode", "")).lower() or "rule"
    tun = bool((cfg.get("tun") or {}).get("enable"))
    main_group = roles.get("main_selector", "")
    relay_group = roles.get("relay_selector", "")
    auto_group = roles.get("automatic", "")
    sub_group = roles.get("subscription_selector", "")
    if not relay_group:
        names = _names(home, allp)
        if names["relay"] in allp:
            relay_group = names["relay"]
            auto_group = names["auto"]
        else:
            for gname, gval in allp.items():
                if (
                    gname != "GLOBAL"
                    and isinstance(gval, dict)
                    and "all" in gval
                    and gval.get("type") == "Selector"
                    and len(gval.get("all") or []) > 1
                ):
                    relay_group = gname
                    break
    main_choice = allp.get(main_group, {}).get("now", "") if main_group else ""
    relay_now = allp.get(relay_group, {}).get("now", "") if relay_group else ""
    relay_leaf = resolve_node(allp, relay_now, auto_name=auto_group or AUTO)
    if not relay_leaf and sub_group and sub_group in allp:
        relay_leaf = resolve_node(
            allp, allp[sub_group].get("now", ""), auto_name=auto_group or AUTO
        )
    if not relay_leaf and relay_now and relay_now not in ("DIRECT", "REJECT"):
        relay_leaf = relay_now
    return {
        "mode": mode,
        "tun": tun,
        "kind": kind,
        "main_group": main_group,
        "main_choice": main_choice,
        "static_chain": roles.get("static_chain", ""),
        "sub_group": sub_group,
        "relay_group": relay_group,
        "relay_node": relay_leaf,
        "candidate_ip": candidate_exit() if home == HOME else "",
        "port": cfg.get("mixed-port"),
        "env_status": environment_status(cfg.get("mixed-port"), cfg),
    }


def health(expected, url):
    from .live import candidate_exit, metadata

    meta = metadata()
    kind = meta.get("kind", "legacy")
    roles = meta.get("roles", {})
    candidate = (
        expected
        or str(meta.get("static_server") or "").strip()
        or (candidate_exit() if kind in ("combined", "standalone", "legacy") else "")
    )
    lines = ["未检测"] * 6
    if kind == "original":
        lines[4] = "不适用 · 原订阅未要求固定出口"
    if kind in ("original", "standalone"):
        lines[3] = "不适用 · 此配置不使用组合中转"
    if not url:
        lines[5] = "不适用 · 未填测试站点（选填）"
    verified = False
    before = None
    try:
        if any(
            it.isup
            and any(
                not ipaddress.ip_address(a.address).is_loopback
                for a in psutil.net_if_addrs().get(n, [])
                if a.family == 2
            )
            for n, it in psutil.net_if_stats().items()
        ):
            lines[0] = "正常 · 本机 IPv4 网络接口已启用"
    except Exception:
        pass
    try:
        port, cfg = ready()
        lines[1] = f"正常 · 控制器响应，代理握手成功 {port}"
    except Exception as exc:
        ctrl_port, ctrl_secret = control_info()
        if not ctrl_port or not ctrl_secret:
            lines[1] = "待确认 · FlClash 本机控制器未开启，请先点下方「控制器设置」并重启 FlClash"
        elif isinstance(exc, ValueError) and str(exc) and len(str(exc)) < 48:
            lines[1] = "待确认 · " + str(exc)
        else:
            lines[1] = "待确认 · 核对控制器、混合端口与内核"
        try:
            env_tag, env_msg = environment_status(None, {})
            lines[2] = f"{env_tag} · {env_msg}"
        except Exception:
            pass
        return lines, False, None
    env_tag, env_msg = environment_status(port, cfg)
    lines[2] = f"{env_tag} · {env_msg}"
    if kind in ("original", "standalone", "combined"):
        target = ""
        if kind != "original":
            target = api("get", roles["main_selector"]).get("now")
        if kind == "original" or target in (
            roles.get("subscription_selector"),
            "DIRECT",
            roles.get("static_only"),
        ):
            v4, v4_err = _probe_ex(port, "https://api.ipify.org", True)
            solo = kind != "original" and target == roles.get("static_only")
            lines[3] = "不适用 · 当前线路无链式中转"
            if solo:
                v6, _ = _probe_ex(port, "https://api6.ipify.org", True) if v4 else ("", "")
                match_ok = (not expected or v4 == expected) and (
                    not candidate or v4 == candidate or not expected
                )
                verified = bool(
                    v4
                    and match_ok
                    and cfg.get("mode") == "rule"
                    and not v6
                    and api("get", roles["main_selector"]).get("now") == target
                    and metadata() == meta
                )
                if not v4:
                    lines[4] = (
                        f"异常 · 当前网络无法直连独立静态出口（{v4_err or '请求失败'}），请检查代理地址/认证或改用链式组合"
                    )
                elif v6:
                    lines[4] = f"异常 · 存在独立 IPv6 出口 {v6}，请核对分流设置"
                elif expected and v4 != expected:
                    lines[4] = f"异常 · 实际出口 {v4} 与预期 {expected} 不符"
                elif cfg.get("mode") != "rule":
                    lines[4] = f"异常 · 当前为 {cfg.get('mode')} 模式，请切回规则模式"
                elif verified:
                    suffix = "（与预期一致）" if (expected or v4 == candidate) else ""
                    lines[4] = f"正常 · 独立静态出口 IPv4 {v4}{suffix}"
                else:
                    lines[4] = f"待确认 · 当前独立静态出口 IPv4 {v4}"
            else:
                if v4:
                    lines[4] = "正常 · 当前线路 IPv4 " + v4
                else:
                    sub_delay = 0
                    if target and target != "DIRECT":
                        try:
                            sub_delay = int(api("delay", target).get("delay") or 0)
                        except Exception:
                            sub_delay = 0
                    if sub_delay > 0 and v4_err == "连接超时":
                        lines[4] = (
                            f"异常 · 订阅节点测速正常（{sub_delay} ms），但经规则出网超时；疑似 FlClash 虚拟网卡（TUN）路由或冲突异常，建议前往「网络急救」排查（支持纯 TUN 修复）"
                        )
                    else:
                        lines[4] = (
                            f"异常 · 当前线路无法连接公网（{v4_err or '请求失败'}），请检查订阅节点或规则模式"
                        )
            if url:
                u = urlsplit(url)
                if (
                    u.scheme != "https"
                    or not u.hostname
                    or u.username is not None
                    or u.path not in ("", "/")
                    or u.query
                    or u.fragment
                ):
                    raise Problem("请输入 HTTPS 主页")
                code, site_err = _probe_ex(port, "https://" + u.hostname + "/")
                lines[5] = (
                    ("正常" if code[:1] in ("2", "3") else "异常")
                    + " · "
                    + (
                        "HTTP " + code
                        if code
                        else f"{site_err or '无响应'}（目标站点可能被当前出口拒绝或超时）"
                    )
                )
            return lines, verified, None
        if target != roles["static_chain"]:
            raise Problem("无法确认当前总线路")
    try:
        before = state()
        if not before[1]:
            raise ValueError()
        relay_delay = api("delay", before[1])["delay"]
        lines[3] = f"正常 · {before[1]} · 延迟 {relay_delay} ms"
    except Exception:
        lines[3] = "异常 · 第一跳中转测速失败，请更换中转节点"
    try:
        if not before or not before[2] or not before[1]:
            raise ValueError()
        delay = api("delay", before[2])["delay"]
        lines[4] = f"正常 · 静态链路 {delay} ms，出口检测中"
        v4, v4_err = _probe_ex(port, "https://api.ipify.org", True)
        v6, _ = _probe_ex(port, "https://api6.ipify.org", True)
        stable = (
            bool(before[0] and before[1] and delay > 0)
            and before == state()
            and (
                kind != "combined"
                or (
                    metadata() == meta
                    and api("get", roles["main_selector"]).get("now") == target
                )
            )
            and before[3] == "rule"
            and before[5] == port
        )
        identity_ok = (not expected or v4 == expected)
        verified = bool(stable and v4 and identity_ok and not v6)
        if not v4:
            if v4_err == "连接超时":
                lines[4] = (
                    f"异常 · 静态链路测速正常（{delay} ms），但经规则出网超时；疑似 FlClash 虚拟网卡（TUN）路由或冲突异常，建议前往「网络急救」排查（支持纯 TUN 修复）"
                )
            else:
                lines[4] = (
                    f"异常 · 第一跳中转正常，但经静态出口（{delay} ms）出网失败（{v4_err or '请求失败'}），请更换中转或检查静态代理认证"
                )
        elif v6:
            lines[4] = f"异常 · 静态链路 {delay} ms，IPv4 {v4}，存在独立 IPv6 出口 {v6}"
        elif expected and v4 != expected:
            lines[4] = f"异常 · 静态链路 {delay} ms，实际出口 {v4} 与预期 {expected} 不符"
        elif before[3] != "rule":
            lines[4] = f"异常 · 当前为 {before[3]} 模式，请先切回规则模式（IPv4 {v4}）"
        elif not stable:
            lines[4] = f"待确认 · 静态链路 {delay} ms，IPv4 {v4}，检测期间模式或中转变化，请重测"
        else:
            note = (
                "（与预期一致）"
                if (expected or (candidate and v4 == candidate))
                else "（未设预期核对）"
            )
            lines[4] = f"正常 · 静态链路 {delay} ms，IPv4 {v4}{note}"
    except Exception:
        if before and before[1]:
            lines[4] = (
                "异常 · 第一跳中转已连通，但无法经静态出口建立连接，请更换中转或检查静态代理认证"
            )
        else:
            lines[4] = "异常 · 核对中转到静态出口的连通性及认证"
    if url:
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username
            or u.query
            or u.fragment
            or u.path not in ("", "/")
            or not re.fullmatch(r"[a-zA-Z0-9.-]+", u.hostname)
        ):
            raise Problem("仅填写 HTTPS 站点主页。")
        code, site_err = _probe_ex(port, "https://" + u.hostname + "/")
        lines[5] = (
            ("正常" if code[:1] in ("2", "3") else "异常")
            + " · "
            + (
                "HTTP " + code
                if code
                else f"{site_err or '请求失败'}（目标站点可能被上游静态出口规则拒绝或超时）"
            )
        )
    return lines, verified, before if verified else None


def check_status(line):
    return {"不适用": "不适用", "正常": "通过", "异常": "失败", "未检测": "未检测"}.get(
        line.split(" · ")[0], "待确认"
    )

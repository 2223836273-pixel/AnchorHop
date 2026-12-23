import base64
import ipaddress
import re
from urllib import parse

import yaml

STATIC_NAME = "固定出口"
RELAY_GROUP = "订阅中转"
AUTO_GROUP = "自动切换"
PROVIDER_NAME = "订阅节点池"
DEFAULT_PROFILE_NAME = "AnchorHop-固定出口"
RESERVED_NAMES = {
    "DIRECT",
    "REJECT",
    "REJECT-DROP",
    "PASS",
    "COMPATIBLE",
    "GLOBAL",
}
DEFAULT_FILTER = "订阅|官网|剩余|流量|到期|超时|已用|总共|重置|网址|更新"
QUIC_REJECT = "AND,((NETWORK,UDP),(DST-PORT,443)),REJECT"
SCENES = (
    (
        "ai",
        "AI 平台",
        ("category-ai-!cn", "openai", "anthropic", "google-gemini"),
        "STATIC",
    ),
    ("google", "Google 账号与服务", ("google",), "STATIC"),
    ("dev", "开发平台", ("github",), "STATIC"),
    ("media", "海外影音", ("youtube", "netflix", "disney", "tiktok"), "RELAY"),
    ("social", "通讯与社媒", ("telegram", "discord", "twitter"), "STATIC"),
    (
        "cn_accel",
        "微软 / 苹果 / Steam 国内",
        ("microsoft@cn", "apple@cn", "steam@cn", "bilibili"),
        "DIRECT",
    ),
    ("ads", "广告与追踪拦截", ("category-ads-all",), "OFF"),
)
SCENE_POLICIES = ("STATIC", "RELAY", "DIRECT", "STATIC_ONLY", "REJECT", "OFF")
FIVE = [
    "GEOSITE,private,DIRECT",
    "GEOIP,private,DIRECT,no-resolve",
    "GEOSITE,cn,DIRECT",
    "GEOIP,CN,DIRECT",
    "MATCH," + STATIC_NAME,
]
TEST = "https://www.gstatic.com/generate_204"
LIMIT = 8 * 1024 * 1024


def default_names():
    return {
        "profile": DEFAULT_PROFILE_NAME,
        "static": STATIC_NAME,
        "relay": RELAY_GROUP,
        "auto": AUTO_GROUP,
        "provider": PROVIDER_NAME,
    }


def _check_name(val, label, *, filename=False):
    if not isinstance(val, str):
        raise Problem(f"{label}必须是文本。")
    s = val.strip()
    if not s:
        raise Problem(f"{label}不能为空。")
    if len(s) > 60 or any(ord(c) < 32 for c in s):
        raise Problem(f"{label}过长或包含非法控制字符（最多 60 个字符）。")
    if filename:
        if s in (".", "..") or re.search(r'[<>:"/\\|?*]', s):
            raise Problem(f'{label}不能包含 \\ / : * ? " < > | 等非法文件名字符。')
    else:
        if "," in s:
            raise Problem(f"{label}不能包含英文逗号（,），以免破坏分流规则。")
        if s.upper() in RESERVED_NAMES:
            raise Problem(f"{label}不能使用 Clash 保留关键字（如 DIRECT、REJECT）。")
    return s


def normalize_names(names=None):
    base = default_names()
    if names is None:
        return base
    if not isinstance(names, dict):
        raise Problem("自定义命名格式不正确。")
    allowed = set(base)
    if not set(names) <= allowed:
        raise Problem("包含不支持的自定义命名项。")
    labels = {
        "profile": "配置名称",
        "static": "固定出口名称",
        "relay": "中转选择组名",
        "auto": "自动选路组名",
        "provider": "订阅节点池名",
    }
    out = {}
    for k, default in base.items():
        raw = names.get(k, "")
        val = (
            default
            if (raw is None or (isinstance(raw, str) and not raw.strip()))
            else raw
        )
        out[k] = _check_name(val, labels[k], filename=(k == "profile"))
    if len({out["static"], out["relay"], out["auto"]}) != 3:
        raise Problem("固定出口名称、中转选择组名与自动选路组名不能重名。")
    return out


def profile_names(obj):
    names = default_names()
    if not isinstance(obj, dict):
        return names
    if obj.get("x-anchorhop", {}).get("kind") in ("combined", "standalone"):
        return normalize_names(obj["x-anchorhop"]["names"])
    proxies = [p for p in (obj.get("proxies") or []) if isinstance(p, dict)]
    chained = next(
        (p for p in proxies if p.get("dialer-proxy") and p.get("name")), None
    )
    if chained:
        names["static"] = str(chained["name"])
        names["relay"] = str(chained["dialer-proxy"])
    elif proxies and proxies[0].get("name"):
        names["static"] = str(proxies[0]["name"])
    groups = [g for g in (obj.get("proxy-groups") or []) if isinstance(g, dict)]
    if not chained:
        sel = next(
            (g for g in groups if g.get("type") == "select" and g.get("name")), None
        )
        if sel:
            names["relay"] = str(sel["name"])
    auto = next(
        (
            g
            for g in groups
            if g.get("type") in ("fallback", "url-test") and g.get("name")
        ),
        None,
    )
    if auto:
        names["auto"] = str(auto["name"])
    providers = obj.get("proxy-providers")
    if isinstance(providers, dict) and providers:
        names["provider"] = str(next(iter(providers)))
    return names


def default_scenes():
    return {k: policy for k, _, _, policy in SCENES}


def normalize_scenes(scenes=None):
    base = default_scenes()
    if scenes is None:
        return base
    if not isinstance(scenes, dict):
        raise Problem("场景分流格式不正确。")
    if not set(scenes) <= set(base):
        raise Problem("包含不支持的场景分流项。")
    out = dict(base)
    for k, val in scenes.items():
        if val not in SCENE_POLICIES:
            raise Problem("包含不支持的场景出站策略。")
        out[k] = val
    return out


def scene_rules(scenes, targets):
    smap = normalize_scenes(scenes)
    # Keep REJECT/DIRECT first, then specific scenes (e.g. youtube/ai) ahead of umbrella `google`.
    policy_tier = {"REJECT": 0, "DIRECT": 1}

    def sort_key(item):
        key = item[0]
        pol = smap[key]
        if pol in policy_tier:
            return (policy_tier[pol], 0)
        return (3 if key == "google" else 2, 0)

    items = sorted(SCENES, key=sort_key)
    out = []
    seen = set()
    for key, _, tags, _ in items:
        policy = smap[key]
        dest = targets.get(policy)
        if not dest:
            continue
        for tag in tags:
            if tag in seen:
                continue
            seen.add(tag)
            out.append(f"GEOSITE,{tag},{dest}")
    return out


def five_rules(static_name=STATIC_NAME):
    return [*FIVE[:-1], "MATCH," + static_name]


class Problem(Exception):
    pass


class FetchProblem(Problem):
    pass


def https(url):
    try:
        if not isinstance(url, str) or not url or any(ord(c) < 32 for c in url):
            return False
        u = parse.urlsplit(url)
        return bool(
            u.scheme == "https"
            and u.hostname
            and u.port != 0
            and u.username is None
            and u.password is None
            and "#" not in url
            and not re.search(r"[\s\\\x00-\x1f]", url)
        )
    except (ValueError, TypeError, AttributeError):
        return False


def download(url, channel="auto", proxy_port=None, allow_cross_host=False):
    from .sources import download as fetch

    return fetch(url, channel, proxy_port, allow_cross_host)


def parse_sub(s):
    if not s:
        raise FetchProblem("订阅来源返回空内容，请检查链接或订阅有效期。")
    uri = r"(?im)^\s*(?:ss|ssr|vmess|vless|trojan|hysteria2?|hy2|tuic|anytls|wireguard|socks5?|https?)://\S+"
    if re.match(uri, s) and not s.lower().startswith(("http://", "https://")):
        return {}
    if re.fullmatch(r"[A-Za-z0-9+/_=\s-]+", s):
        try:
            if re.match(uri, base64.urlsafe_b64decode(s + "===").decode()):
                return {}
        except Exception:
            pass
    try:
        obj = yaml.safe_load(s)
    except yaml.YAMLError:
        raise FetchProblem(
            "订阅来源返回内容不是有效的 Clash 订阅（可能是拦截页或需开启代理后再拉取）。"
        ) from None
    if (
        not isinstance(obj, dict)
        or not isinstance(obj.get("proxies"), list)
        or not any(
            isinstance(p, dict) and p.get("server") and p.get("type")
            for p in obj["proxies"]
        )
    ):
        raise FetchProblem(
            "节点为空或未识别到内置节点。请使用带节点的 Clash 订阅，或读取本机订阅。"
        )
    for key, typ in (
        ("proxy-groups", list),
        ("rules", list),
        ("rule-providers", dict),
        ("proxy-providers", dict),
        ("x-anchorhop", dict),
    ):
        if key in obj and not isinstance(obj[key], typ):
            raise FetchProblem("订阅字段格式异常")
    return obj


def routes(obj, static_name=STATIC_NAME):
    raw = obj.get("rules") or []
    if not isinstance(raw, list) or len(raw) > 50000:
        raise Problem("规则栏格式异常或超过五万条。")
    groups = {
        g.get("name"): g.get("proxies")
        for g in (obj.get("proxy-groups") or [])
        if isinstance(g, dict)
    }
    base_five = five_rules(static_name)
    out = base_five[:2]
    skipped = 0
    sets = {}
    for line in raw:
        if (
            not isinstance(line, str)
            or len(line) > 2048
            or re.search(r"[\x00-\x1f]", line)
        ):
            skipped += 1
            continue
        a = [x.strip() for x in line.split(",")]
        if a[0] in ("MATCH", "FINAL"):
            break
        flag = a[-1] == "no-resolve"
        if flag:
            a.pop()
        if (
            len(a) != 3
            or not all(a)
            or a[0]
            not in [
                "DOMAIN",
                "DOMAIN-SUFFIX",
                "DOMAIN-KEYWORD",
                "IP-CIDR",
                "IP-CIDR6",
                "PROCESS-NAME",
                "PROCESS-PATH",
                "GEOIP",
                "GEOSITE",
                "IP-ASN",
                "RULE-SET",
            ]
            or re.search("[()]", a[1])
        ):
            skipped += 1
            continue
        kind, v, target = a
        if kind in ("IP-CIDR", "IP-CIDR6"):
            try:
                ipaddress.ip_network(v, strict=False)
            except ValueError:
                skipped += 1
                continue
        if kind == "RULE-SET":
            p = (obj.get("rule-providers") or {}).get(v)
            if (
                not isinstance(p, dict)
                or p.get("type") != "http"
                or not https(p.get("url", ""))
                or p.get("behavior") not in ("domain", "ipcidr", "classical")
                or p.get("format", "yaml") not in ("yaml", "text", "mrs")
                or not re.fullmatch(r"[\w.-]+", v)
            ):
                skipped += 1
                continue
            sets[v] = dict(
                type="http",
                url=p["url"],
                behavior=p["behavior"],
                format=p.get("format", "yaml"),
                interval=86400,
            )
        options = groups.get(target)
        if target in (
            "REJECT",
            "REJECT-DROP",
            "Hijacking",
            "🛑 全球拦截",
        ) or options == ["REJECT"]:
            dest = "REJECT-DROP" if target == "REJECT-DROP" else "REJECT"
        elif (
            target == "DIRECT"
            or options == ["DIRECT"]
            or re.search(
                r"直连|国内|China-Websites|China-Media|Bilibili|iQiyi|^CN$|^China$",
                target,
                re.IGNORECASE,
            )
        ):
            if kind in ("GEOIP", "GEOSITE") and v.lower() in ("cn", "private"):
                out.append(kind + "," + v + ",DIRECT" + (",no-resolve" if flag else ""))
            elif kind in ("IP-CIDR", "IP-CIDR6"):
                out.append(
                    "AND,(("
                    + kind
                    + ","
                    + v
                    + ",no-resolve),(GEOIP,CN,no-resolve)),DIRECT"
                )
            else:
                out.append(
                    "AND,(("
                    + kind
                    + ","
                    + v
                    + "),(OR,((GEOSITE,cn),(GEOIP,CN,no-resolve)))),DIRECT"
                )
            continue
        else:
            dest = static_name
        out.append(kind + "," + v + "," + dest + (",no-resolve" if flag else ""))
    count = len(out) - 2
    return out + base_five[2:], sets, count, skipped


def build(
    args,
    fetch=download,
    protocol="socks5",
    strategy=0,
    filters=DEFAULT_FILTER,
    manual="",
    names=None,
):
    url, ip, port, user, pwd = args
    if not https(url):
        raise Problem("请粘贴完整的 HTTPS 订阅链接。")
    try:
        ipaddress.IPv4Address(ip)
        if not 1 <= int(port) <= 65535:
            raise ValueError()
    except ValueError:
        raise Problem("请检查静态 IPv4 和端口。")
    if not all(1 <= len(x.encode()) <= 255 for x in (user, pwd)):
        raise Problem("请检查账号和密码。")
    if (
        protocol not in ("socks5", "http")
        or type(strategy) != int
        or strategy not in (0, 1, 2)
    ):
        raise Problem("中转设置不正确")
    nset = normalize_names(names)
    static_name = nset["static"]
    relay_name = nset["relay"]
    auto_name = nset["auto"]
    provider_name = nset["provider"]
    rules, sets, n, k = (
        routes(parse_sub(fetch(url)), static_name=static_name)
        if fetch
        else (five_rules(static_name), {}, 0, 0)
    )
    check = {
        "enable": True,
        "url": TEST,
        "interval": 300,
        "lazy": False,
        "timeout": 6000,
        "expected-status": "204",
    }
    provider = {
        "type": "http",
        "url": url,
        "interval": 86400,
        "header": {"User-Agent": ["clash.meta"]},
        "exclude-filter": "|".join(
            re.escape(x.strip()) for x in filters.split("|") if x.strip()
        ),
        "health-check": check,
    }
    fixed_exit = {
        "type": protocol,
        "name": static_name,
        "server": ip,
        "port": int(port),
        "username": user,
        "password": pwd,
        "udp": False,
        "dialer-proxy": relay_name,
    }
    groups = [
        {
            "name": relay_name,
            "type": "select",
            "proxies": [auto_name],
            "use": [provider_name],
        },
        {
            "name": auto_name,
            "type": "fallback",
            "use": [provider_name],
            "url": TEST,
            "interval": 300,
            "lazy": False,
        },
    ]

    if (
        len(filters) > 800
        or len(manual) > 256
        or any(ord(x) < 32 for x in filters + manual)
    ):
        raise Problem("过滤词或节点名过长或含有控制字符。")
    if not provider["exclude-filter"]:
        provider.pop("exclude-filter")
    if strategy == 1:
        groups[1].update(type="url-test", tolerance=100)
    if strategy == 2:
        if not manual.strip() or manual in (
            "DIRECT",
            "REJECT",
            static_name,
            auto_name,
            relay_name,
        ):
            raise Problem("请填写准确节点名")
        fixed_group = manual + " · 固定"
        groups[0]["proxies"] = [fixed_group, auto_name]
        groups.insert(
            1,
            {
                "name": fixed_group,
                "type": "select",
                "use": [provider_name],
                "filter": "^" + re.escape(manual) + "$",
                "empty-fallback": "REJECT",
            },
        )
    conf = {
        "mode": "rule",
        "proxy-providers": {provider_name: provider},
        "proxies": [fixed_exit],
        "proxy-groups": groups,
        "rules": rules,
    }
    if sets:
        conf["rule-providers"] = sets
    note = (
        f"采用 {n} 条订阅来源匹配条件，引用 {len(sets)} 个远程规则集。"
        if n
        else "没有可用订阅来源条件，采用通用五条规则。"
    ) + (f"跳过 {k} 条不兼容规则。" if k else "")
    return "# AnchorHop-4 auto\n" + yaml.safe_dump(
        conf, allow_unicode=True, sort_keys=False, width=4096
    ), note


def restore(s):
    o = yaml.safe_load(s)
    p = o["proxies"][0]
    providers = o.get("proxy-providers") or {}
    provider = next(iter(providers.values()))
    return [
        provider["url"],
        p["server"],
        str(p["port"]),
        p["username"],
        p["password"],
    ]


def restore_detail(s, fallback_profile=""):
    o = yaml.safe_load(s)
    p = o["proxies"][0]
    providers = o.get("proxy-providers") or {}
    provider = next(iter(providers.values()))
    account = [
        provider["url"],
        p["server"],
        str(p["port"]),
        p["username"],
        p["password"],
    ]
    protocol = str(p.get("type", "socks5")).lower()
    groups = o.get("proxy-groups") or []
    strategy = 2 if len(groups) == 3 else int(groups[-1].get("type") == "url-test")
    manual = (
        str(groups[1].get("name", "")).removesuffix(" · 固定")
        if len(groups) == 3
        else ""
    )
    filters = re.sub(r"\\(.)", r"\1", str(provider.get("exclude-filter", "")))
    names = profile_names(o)
    if fallback_profile:
        names["profile"] = fallback_profile
    return account, protocol, strategy, filters, manual, names


def display_name(ip, alias, mode="tail", chain=True):
    addr = str(ipaddress.IPv4Address(ip))
    return (
        ("链式静态" if chain else "独立静态")
        + " · "
        + _check_name(alias, "出口名")
        + {"none": "", "tail": " · •••." + addr.split(".")[-1], "full": " · " + addr}[
            mode
        ]
    )


def clean_nodes(obj, filters=DEFAULT_FILTER, reserved=()):
    from collections import Counter

    items = obj.get("proxies", [])
    counts = Counter(
        p.get("name")
        for p in items
        if isinstance(p, dict) and isinstance(p.get("name"), str)
    )
    kept = []
    removed = []
    for p in items:
        n = p.get("name") if isinstance(p, dict) else ""
        if not isinstance(n, str):
            n = ""
        hit = next(
            (
                k.strip()
                for k in filters.split("|")
                if k.strip() and k.strip().casefold() in n.casefold()
            ),
            None,
        )
        if not n or not n.strip() or any(ord(c) < 32 for c in n):
            reason = "名称无效"
        elif hit:
            reason = "匹配 " + hit
        elif counts[n] > 1 or n in reserved or n.upper() in RESERVED_NAMES:
            reason = "重名或保留名"
        elif (
            p.get("dialer-proxy")
            or p.get("proxy")
            or p.get("interface-name")
            or p.get("routing-mark")
        ):
            reason = "非独立节点，含上游或接口依赖"
        elif (
            not p.get("type")
            or not p.get("server")
            or not str(p.get("port", "")).isdecimal()
            or not 0 < int(p["port"]) <= 65535
        ):
            reason = "节点字段不完整"
        else:
            kept.append(p)
            continue
        removed.append((n, reason))
    return kept, removed


def dump_config(obj):
    raw = yaml.safe_dump(obj, allow_unicode=True, sort_keys=False, width=4096)
    if len(raw.encode()) > LIMIT:
        raise Problem("生成内容超过 8 MB")
    return raw


def build_original(obj):
    if not obj.get("proxies"):
        raise Problem("原订阅没有节点")
    for key in ("rule-providers", "proxy-providers"):
        for provider in (obj.get(key) or {}).values():
            path = str(provider.get("path", "")).replace(chr(92), "/")
            if path.startswith("/") or ":" in path or ".." in path.split("/"):
                raise Problem("原订阅包含不安全的外部文件引用，请先核对来源")
            if provider.get("url") and not https(provider["url"]):
                raise Problem("原订阅含非 HTTPS 资源，请先核对来源")
    allowed = (
        "proxies",
        "proxy-groups",
        "rules",
        "rule-providers",
        "proxy-providers",
        "sub-rules",
        "mode",
        "dns",
        "sniffer",
        "hosts",
        "geodata-mode",
        "ipv6",
    )
    return dump_config({k: obj[k] for k in allowed if k in obj})


def build_standalone(
    account,
    protocol="socks5",
    names=None,
    ip_display="tail",
    main="总线路选择",
    scenes=None,
    enable_scenes=False,
    quic_reject=False,
):
    n = normalize_names(names)
    smap = normalize_scenes(scenes)
    _, ip, port, user, pwd = account
    if (
        protocol not in ("http", "socks5")
        or not str(port).isdecimal()
        or not 1 <= int(port) <= 65535
        or not 1 <= len(user.encode()) <= 255
        or not 1 <= len(pwd.encode()) <= 255
    ):
        raise Problem("检查固定出口协议、端口和凭据")
    try:
        solo = display_name(ip, n["static"], ip_display, False)
    except ValueError:
        raise Problem("请填写有效 IPv4") from None
    main = _check_name(main, "总线路组")
    if main == solo:
        raise Problem("组名冲突")
    srules = (
        scene_rules(smap, {"DIRECT": "DIRECT", "REJECT": "REJECT"})
        if enable_scenes
        else []
    )
    mid = ([QUIC_REJECT] if quic_reject else []) + srules
    return dump_config(
        {
            "mode": "rule",
            "proxies": [
                dict(
                    name=solo,
                    type=protocol,
                    server=ip,
                    port=int(port),
                    username=user,
                    password=pwd,
                    udp=False,
                )
            ],
            "proxy-groups": [dict(name=main, type="select", proxies=[solo, "DIRECT"])],
            "rules": [*FIVE[:2], *mid, *five_rules(main)[2:]],
            "x-anchorhop": dict(
                kind="standalone",
                names=n,
                scenes=smap,
                enable_scenes=bool(enable_scenes),
                quic_reject=bool(quic_reject),
                static_server=ip,
                roles=dict(main_selector=main, static_only=solo),
            ),
        }
    )


def build_combined(
    obj,
    account,
    protocol="socks5",
    names=None,
    ip_display="tail",
    main="出口开关",
    subscription="",
    preferred="",
    strategy=0,
    filters=DEFAULT_FILTER,
    rows=None,
    scenes=None,
    enable_scenes=False,
    quic_reject=False,
):
    from .live import attach

    smap = normalize_scenes(scenes)
    conf = yaml.safe_load(
        build_standalone(
            account,
            protocol,
            names,
            ip_display,
            main,
            scenes=smap,
            enable_scenes=enable_scenes,
            quic_reject=quic_reject,
        )
    )
    meta = conf["x-anchorhop"]
    n = meta["names"]
    roles = meta["roles"]
    main = roles["main_selector"]
    chain = display_name(account[1], n["static"], ip_display)
    relay = n["relay"]
    auto = n["auto"]
    sub = _check_name(subscription, "订阅原线路") if str(subscription or "").strip() else relay
    merged = sub == relay
    roles.update(
        static_chain=chain,
        relay_selector=relay,
        subscription_selector=sub,
        automatic=auto,
    )
    expected_unique = 5 if merged else 6
    if len(set(roles.values())) != expected_unique:
        raise Problem("代理组或出口重名")
    nodes, _ = clean_nodes(obj, filters, roles.values())
    pool = [p["name"] for p in nodes]
    if not pool:
        raise Problem("无可选节点，请检查过滤条件")
    if preferred and preferred not in pool:
        raise Problem("首选节点已失效，请重新选择")
    meta.update(
        kind="combined",
        preferred=preferred,
        scenes=smap,
        enable_scenes=bool(enable_scenes),
        quic_reject=bool(quic_reject),
        static_server=account[1],
    )
    solo = conf["proxies"][0]
    conf["proxies"] = nodes + [solo, dict(solo, name=chain, **{"dialer-proxy": relay})]
    candidates = [auto] + pool
    main_proxies = [chain, sub, "DIRECT"] if merged else [chain, sub, solo["name"], "DIRECT"]
    groups = [
        dict(name=main, type="select", proxies=main_proxies),
        dict(
            name=relay,
            type="select",
            proxies=([preferred] if preferred else [])
            + [x for x in candidates if x != preferred],
        ),
    ]
    if not merged:
        groups.append(dict(name=sub, type="select", proxies=candidates))
    groups.append(
        dict(
            name=auto,
            type="url-test" if strategy == 1 else "fallback",
            proxies=pool,
            url=TEST,
            interval=300,
            lazy=False,
            hidden=True,
            **({"tolerance": 100} if strategy == 1 else {}),
        )
    )
    conf["proxy-groups"] = groups
    srules = (
        scene_rules(
            smap,
            {
                "DIRECT": "DIRECT",
                "REJECT": "REJECT",
                "STATIC": chain,
                "STATIC_ONLY": solo["name"],
                "RELAY": sub,
            },
        )
        if enable_scenes
        else []
    )
    mid = ([QUIC_REJECT] if quic_reject else []) + srules
    conf["rules"] = [*FIVE[:2], *mid, *five_rules(main)[2:]]
    raw = attach(conf, rows or [])
    if len(raw.encode()) > LIMIT:
        raise Problem("组合配置超过 8 MB")
    return raw


def build_selected(selected, obj, account, **opts):
    out = {}
    for k in selected:
        if k == "original":
            out[k] = build_original(obj)
        elif k == "standalone":
            out[k] = build_standalone(
                account,
                **{
                    a: b
                    for a, b in opts.items()
                    if a
                    in (
                        "protocol",
                        "names",
                        "ip_display",
                        "main",
                        "scenes",
                        "enable_scenes",
                        "quic_reject",
                    )
                },
            )
        elif k == "combined":
            out[k] = build_combined(obj, account, **opts)
        else:
            raise Problem("配置类型错误")
    if not out:
        raise Problem("至少选择一份配置")
    return out

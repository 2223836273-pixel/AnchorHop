import http.client as http
import os
import socket
import sqlite3
import ssl
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib import error, request

import yaml

from backend.anchorhop import dashboard, net
from backend.anchorhop import live as l
from backend.anchorhop import rules as r
from backend.anchorhop import sources as src


def sample():
    return dict(
        proxies=[
            dict(name=name, type="socks5", server="192.0.2.2", port=1080)
            for name in ["示例 🇺🇳 1x", "Example", "剩余 3"]
        ],
        rules=["MATCH,DIRECT"],
    )


account = ["", "192.0.2.8", "1080", "demo", "example"]
kinds = ["original", "standalone", "combined"]


class Phase3(unittest.TestCase):
    def test_selections(self):
        for mask in range(1, 8):
            keys = [k for i, k in enumerate(kinds) if mask & (1 << i)]
            data = r.build_selected(
                keys, sample() if keys != ["standalone"] else None, account
            )
            self.assertEqual(list(data), keys)
        orig, solo, full = map(yaml.safe_load, data.values())
        self.assertEqual(orig, sample())
        self.assertNotIn("dialer-proxy", solo["proxies"][0])
        self.assertEqual(len(full["proxy-groups"]), 3)
        self.assertTrue(full["proxy-groups"][-1].get("hidden"))
        self.assertEqual(len(full["proxy-groups"][0]["proxies"]), 3)
        self.assertEqual(full["rules"][-1], "MATCH,出口开关")
        self.assertEqual(len(full["rule-providers"]), 16)
        self.assertTrue(
            all(
                v.get("type") == "inline" and "path" not in v
                for v in full["rule-providers"].values()
            )
        )
        self.assertEqual(len(full["proxies"]), 4)
        self.assertTrue(l.linked(full))
        for mode, tail in [("none", "出口"), ("tail", "•••.8"), ("full", account[1])]:
            self.assertTrue(r.display_name(account[1], "出口", mode).endswith(tail))

    def test_clean(self):
        o = sample()
        o["proxies"] += [
            dict(o["proxies"][0], name="bad", **{"dialer-proxy": "bad"}),
            o["proxies"][1],
        ]
        nodes, excluded = r.clean_nodes(o)
        self.assertEqual((len(nodes), len(excluded)), (1, 4))
        self.assertIn("🇺🇳", nodes[0]["name"])
        with self.assertRaises(r.Problem):
            r.build_combined(o, account, preferred="missing")

    def test_groups_and_policy(self):
        original = sample()
        original["proxy-groups"] = [
            {"type": "select", "name": "Group", "proxies": ["Example"]}
        ]
        original["rules"] = ["MATCH,Group"]
        self.assertEqual(yaml.safe_load(r.build_original(original)), original)
        data = yaml.safe_load(
            r.build_combined(
                original,
                account,
                main="Mode",
                subscription="Pool",
                preferred="Example",
                strategy=1,
                rows=[["DOMAIN", "example.org", "STATIC_ONLY"]],
            )
        )
        main, relay, sub, auto = data["proxy-groups"]
        self.assertEqual(relay["proxies"][0], "Example")
        self.assertEqual(set(sub["proxies"]), set(relay["proxies"]))
        self.assertEqual(auto["type"], "url-test")
        self.assertEqual(data["rules"][-1], "MATCH,Mode")
        self.assertEqual(data["proxies"][-1]["dialer-proxy"], relay["name"])
        self.assertEqual(main["proxies"][1], "Pool")
        self.assertIn(
            "DOMAIN,example.org",
            data["rule-providers"]["AnchorHop-exact-STATIC_ONLY"]["payload"],
        )
        with self.assertRaises(r.Problem):
            r.build_combined(original, account, main="Pool", subscription="Pool")

    def test_geosite_scene_routing(self):
        # Simple mode default: minimal working baseline, NO scene hijack, NO forced QUIC/ads/geo-auto-update
        solo = yaml.safe_load(r.build_standalone(account))
        self.assertNotIn("geo-auto-update", solo)
        self.assertNotIn(r.QUIC_REJECT, solo["rules"])
        self.assertNotIn("GEOSITE,category-ads-all,REJECT", solo["rules"])
        self.assertIn("GEOSITE,cn,DIRECT", solo["rules"])
        self.assertIn("GEOIP,CN,DIRECT", solo["rules"])
        self.assertEqual(solo["rules"][-1], "MATCH,总线路选择")

        original = sample()
        original["rules"] = [
            "DOMAIN,legacy-airport.example.org,REJECT",
            "DOMAIN-SUFFIX,legacy-overseas.example.org,Global",
            "MATCH,Global",
        ]
        simple_comb = yaml.safe_load(
            r.build_combined(
                original,
                account,
                main="总出口开关",
                subscription="纯订阅节点",
            )
        )
        self.assertFalse(simple_comb["x-anchorhop"]["enable_scenes"])
        self.assertNotIn("DOMAIN,legacy-airport.example.org,REJECT", simple_comb["rules"])
        self.assertNotIn("GEOSITE,youtube,纯订阅节点", simple_comb["rules"])
        self.assertEqual(simple_comb["rules"][-1], "MATCH,总出口开关")
        self.assertEqual(len(simple_comb["rule-providers"]), 16)

        # Advanced GEOSITE scene mode (explicitly enabled)
        comb = yaml.safe_load(
            r.build_combined(
                original,
                account,
                main="总出口开关",
                subscription="纯订阅节点",
                enable_scenes=True,
                quic_reject=True,
            )
        )
        chain_name = comb["x-anchorhop"]["roles"]["static_chain"]
        self.assertTrue(comb["x-anchorhop"]["enable_scenes"])
        self.assertIn(r.QUIC_REJECT, comb["rules"])
        self.assertIn(f"GEOSITE,openai,{chain_name}", comb["rules"])
        self.assertIn(f"GEOSITE,category-ai-!cn,{chain_name}", comb["rules"])
        self.assertIn(f"GEOSITE,google,{chain_name}", comb["rules"])
        self.assertIn(f"GEOSITE,github,{chain_name}", comb["rules"])
        self.assertIn("GEOSITE,youtube,纯订阅节点", comb["rules"])
        self.assertIn("GEOSITE,netflix,纯订阅节点", comb["rules"])
        self.assertIn("GEOSITE,microsoft@cn,DIRECT", comb["rules"])
        # YouTube (media) MUST outrank broad GEOSITE,google so streaming stays on relay
        self.assertLess(
            comb["rules"].index("GEOSITE,youtube,纯订阅节点"),
            comb["rules"].index(f"GEOSITE,google,{chain_name}"),
        )
        # Ads blocking defaults to OFF even in advanced mode
        self.assertNotIn("GEOSITE,category-ads-all,REJECT", comb["rules"])
        self.assertEqual(comb["rules"][-1], "MATCH,总出口开关")
        # Personal 16 rule-sets always outrank GEOSITE scenes
        self.assertTrue(
            comb["rules"].index("RULE-SET,AnchorHop-pair-DIRECT,DIRECT")
            < comb["rules"].index("GEOSITE,microsoft@cn,DIRECT")
            < comb["rules"].index(f"GEOSITE,openai,{chain_name}")
        )
        # Custom scene override (enable ads, route media to static chain)
        custom = yaml.safe_load(
            r.build_combined(
                original,
                account,
                enable_scenes=True,
                scenes={"media": "STATIC", "ads": "REJECT"},
            )
        )
        c_chain = custom["x-anchorhop"]["roles"]["static_chain"]
        self.assertIn("GEOSITE,category-ads-all,REJECT", custom["rules"])
        self.assertIn(f"GEOSITE,youtube,{c_chain}", custom["rules"])

    def test_same_host_channels(self):
        from unittest.mock import MagicMock

        url = "https://example.org"
        handler = src.Redirect()
        self.assertEqual(
            handler.redirect_request(
                request.Request(url), None, 302, "", {}, url + "/next"
            ).host,
            "example.org",
        )
        with self.assertRaises(r.FetchProblem):
            handler.redirect_request(
                request.Request(url), None, 302, "", {}, "http://example.org"
            )
        for channel in ("system", "auto", "direct", "flclash"):
            with (
                patch(
                    "backend.anchorhop.core.port_app", return_value="FlClashCore.exe"
                ),
                patch.object(request.HTTPSHandler, "https_open") as send,
            ):
                response = MagicMock()
                response.code = 200
                response.__enter__.return_value.headers = {}
                response.__enter__.return_value.read.return_value = b"sample"
                send.return_value = response
                self.assertEqual(r.download(url, channel, 1234), "sample")
                if channel == "flclash":
                    self.assertEqual(send.call_args.args[-1].host, "127.0.0.1:1234")

    def test_database(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d).resolve()
            (home / "profiles").mkdir()
            db = home / "database.sqlite"
            c = sqlite3.connect(db)
            c.execute("create table profiles(id integer,label text,type text)")
            for i, (k, raw) in enumerate(
                r.build_selected(kinds, sample(), account).items()
            ):
                c.execute("insert into profiles values(?,?,'custom')", (i, k))
                (home / f"profiles/{i}.yaml").write_text(raw, "utf8")
            c.commit()
            c.close()
            old = db.read_bytes()
            self.assertEqual([v[0] for v in src.catalog(home)], [0])
            self.assertEqual(db.read_bytes(), old)

    def test_download(self):
        for exc in [
            socket.gaierror(),
            ConnectionRefusedError(),
            ConnectionResetError(),
            ssl.SSLEOFError(),
            ssl.SSLCertVerificationError(),
            TimeoutError(),
            http.IncompleteRead(b""),
            http.RemoteDisconnected(),
            *[
                error.HTTPError(
                    "https://example.invalid/private", n, "private", {}, None
                )
                for n in (401, 403, 429, 500)
            ],
        ]:
            with (
                patch.object(request, "build_opener") as op,
                self.assertRaises(r.FetchProblem) as raised,
            ):
                op.return_value.open.side_effect = exc
                r.download("https://example.invalid/private")
            self.assertNotIn("private", str(raised.exception))
        with (
            patch("backend.anchorhop.core.port_app", return_value="other.exe"),
            self.assertRaises(r.FetchProblem),
        ):
            r.download("https://example.org", "flclash", 1234)
        for data in [b"<html>", b""]:
            with (
                patch.object(request, "build_opener") as op,
                self.assertRaises(r.FetchProblem),
            ):
                op.return_value.open.return_value.__enter__.return_value.read.return_value = data
                r.download("https://example.org")
        args = (
            request.Request("https://example.org"),
            None,
            302,
            "",
            {},
            "https://example.net",
        )
        with self.assertRaises(src.CrossHost) as ctx:
            src.Redirect().redirect_request(*args)
        self.assertEqual(
            src.Redirect(ctx.exception.pair).redirect_request(*args).host, "example.net"
        )

    def test_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            folder = root / "profiles"
            folder.mkdir()
            a = folder / "1.yaml"
            b = folder / "2.yaml"
            for p in (a, b):
                p.write_text(r.build_combined(sample(), account), "utf8")
            with (
                patch.object(l, "HOME", root),
                patch.object(l, "BASE", root),
                patch.object(l, "source_info", return_value=(a, "rule")) as source,
            ):
                rows = [["DOMAIN", "example.org", "STATIC_ONLY"]]
                ctx = l.context()
                l.write_rows(rows, ctx)
                self.assertEqual(l.readrows(), rows)
                updated_a = yaml.safe_load(a.read_text("utf8"))
                self.assertIn(
                    "DOMAIN,example.org",
                    updated_a["rule-providers"]["AnchorHop-exact-STATIC_ONLY"][
                        "payload"
                    ],
                )
                source.return_value = (b, "rule")
                self.assertEqual(l.readrows(), [])
                with self.assertRaises(r.Problem):
                    l.write_rows(rows, ctx)
                source.return_value = (a, "rule")
                ctx2 = l.context()
                before_a = a.read_bytes()
                orig = l.atomic

                def fail(path, blob):
                    if path == a:
                        raise OSError()
                    orig(path, blob)

                with patch.object(l, "atomic", fail), self.assertRaises(r.Problem):
                    l.write_rows([], ctx2)
                self.assertEqual(l.readrows(), rows)
                self.assertEqual(a.read_bytes(), before_a)

    def test_kernel(self):
        exe = Path(os.getenv("ANCHORHOP_TEST_CORE", ""))
        if not exe.is_file():
            self.skipTest("optional local core")
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, USERPROFILE=d, APPDATA=d, LOCALAPPDATA=d, HOME=d)
            for kind, raw in r.build_selected(kinds, sample(), account).items():
                path = Path(d) / "sample.yaml"
                path.write_text(raw, "utf8")
                proc = subprocess.run(
                    [str(exe), "-t", "-c", str(path)],
                    env=env,
                    cwd=d,
                    capture_output=True,
                    timeout=15,
                )
                print("L2", kind, proc.returncode)
                self.assertEqual(proc.returncode, 0)

            path.write_text("proxies: [broken", "utf8")
            bad = subprocess.run(
                [str(exe), "-t", "-c", str(path)],
                env=env,
                cwd=d,
                capture_output=True,
                timeout=15,
            )
            self.assertNotEqual(bad.returncode, 0)

    def test_roles(self):
        meta = yaml.safe_load(r.build_combined(sample(), account))["x-anchorhop"]
        roles = meta["roles"]
        for key, out in [
            ("DIRECT", "D"),
            ("REJECT", "X"),
            ("subscription_selector", "R"),
            ("static_only", "S"),
            ("static_chain", "J"),
            ("unknown", "?"),
        ]:
            self.assertEqual(dashboard.route([roles.get(key, key)], names=meta), out)
        self.assertEqual(
            [
                net.check_status(k + " · 说明")
                for k in ["正常", "异常", "待确认", "未检测", "不适用"]
            ],
            ["通过", "失败", "待确认", "未检测", "不适用"],
        )
        with patch.object(l, "metadata", return_value=meta):
            self.assertEqual(net._names()["static"], roles["static_chain"])

    def test_migration(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            folder = root / "profiles"
            folder.mkdir()
            p = folder / "1.yaml"
            p.write_text(
                r.build(
                    ["https://example.org"] + account[1:], None, "socks5", 0, "", ""
                )[0],
                "utf8",
            )
            p.write_text(l.attach(yaml.safe_load(p.read_text("utf8")), []), "utf8")
            pref = root / "overrides-v2.json"
            pref.write_text('[["DOMAIN","example.org","STATIC"]]')
            with (
                patch.object(l, "HOME", root),
                patch.object(l, "BASE", root),
                patch.object(l, "PREF", pref),
                patch.object(l, "source_info", return_value=(p, "rule")),
            ):
                self.assertEqual(l.context()[0], "legacy")
                self.assertEqual(l.readrows()[0][2], "STATIC")
                l.write_rows([])
                self.assertEqual(l.readrows(), [])
                self.assertTrue(l.storage().with_suffix(".previous").is_file())

    def test_health_roles(self):
        for m in [
            {"kind": "original"},
            yaml.safe_load(r.build_standalone(account))["x-anchorhop"],
        ]:
            with (
                patch.object(l, "metadata", return_value=m),
                patch.object(net, "ready", return_value=(1, {"mode": "rule"})),
                patch.object(net, "environment", return_value="test"),
                patch.object(
                    net,
                    "api",
                    return_value={"now": m.get("roles", {}).get("static_only")},
                ),
                patch.object(net, "probe", side_effect=[account[1], ""]),
            ):
                lines, ok, _ = net.health(account[1], "")
                self.assertEqual(net.check_status(lines[2]), "通过")
                self.assertEqual(net.check_status(lines[3]), "不适用")
                self.assertEqual(ok, m["kind"] == "standalone")
                self.assertEqual(net.check_status(lines[5]), "不适用")

    def test_v120_env_status_and_diagnostics(self):
        # Global mode must fail Step 3 cleanly
        with patch.object(net, "environment", return_value="TUN 开 / 系统代理关"):
            tag, msg = net.environment_status(7890, {"mode": "global"})
            self.assertEqual(tag, "异常")
            self.assertIn("全局模式", msg)
            tag_ok, msg_ok = net.environment_status(7890, {"mode": "rule"})
            self.assertEqual(tag_ok, "正常")
            self.assertNotIn("。，", msg_ok)

        # Conflict virtual NIC (e.g. Tailscale) with TUN ON triggers explicit warning
        with (
            patch.object(net, "conflict_tunnels", return_value=["Tailscale"]),
            patch("winreg.OpenKey", side_effect=OSError),
        ):
            tag_tun, msg_tun = net.environment_status(
                7890, {"mode": "rule", "tun": {"enable": True}}
            )
            self.assertEqual(tag_tun, "待确认")
            self.assertIn("Tailscale", msg_tun)

        # Healthy combined chain without manually typing expected IP passes cleanly
        meta = yaml.safe_load(r.build_combined(sample(), account))["x-anchorhop"]
        fake_state = (
            "Example",
            "Example",
            meta["roles"]["static_chain"],
            "rule",
            ("Example",),
            7890,
            None,
        )
        with (
            patch.object(l, "metadata", return_value=meta),
            patch.object(net, "ready", return_value=(7890, {"mode": "rule", "tun": {"enable": True}})),
            patch.object(net, "environment", return_value="TUN 开 / 系统代理关"),
            patch.object(net, "state", return_value=fake_state),
            patch.object(
                net,
                "api",
                side_effect=lambda op, name="", *a, **kw: {"now": meta["roles"]["static_chain"]}
                if op == "get"
                else {"delay": 42},
            ),
            patch.object(net, "probe", side_effect=[account[1], ""]),
        ):
            lines, ok, snap = net.health("", "")
            self.assertTrue(ok)
            self.assertEqual(net.check_status(lines[2]), "通过")
            self.assertEqual(net.check_status(lines[3]), "通过")
            self.assertEqual(net.check_status(lines[4]), "通过")
            self.assertEqual(net.check_status(lines[5]), "不适用")

        # Node delay OK + rule-mode timeout yields TUN/DNS guidance
        with (
            patch.object(l, "metadata", return_value=meta),
            patch.object(net, "ready", return_value=(7890, {"mode": "rule", "tun": {"enable": True}})),
            patch.object(net, "environment", return_value="TUN 开 / 系统代理关"),
            patch.object(net, "state", return_value=fake_state),
            patch.object(
                net,
                "api",
                side_effect=lambda op, name="", *a, **kw: {"now": meta["roles"]["subscription_selector"]}
                if op == "get"
                else {"delay": 244},
            ),
            patch.object(net, "_probe_ex", return_value=("", "连接超时")),
        ):
            lines, ok, _ = net.health("", "")
            self.assertFalse(ok)
            self.assertIn("244 ms", lines[4])
            self.assertIn("TUN", lines[4])

        # switch_main updates main_selector and verifies readback
        calls = []
        target_sub = meta["roles"]["subscription_selector"]

        def fake_api(op, name="", value=None, **kw):
            calls.append((op, name, value))
            if op == "get":
                now = target_sub if any(c[0] == "select" for c in calls) else meta["roles"]["static_chain"]
                return {"now": now, "all": [meta["roles"]["static_chain"], target_sub, "DIRECT"]}
            return True

        with (
            patch.object(l, "metadata", return_value=meta),
            patch.object(net, "api", side_effect=fake_api),
        ):
            self.assertEqual(net.switch_main(target_sub), target_sub)

    def test_v101_quic_noresolve_userinfo_and_diag(self):
        from urllib import request as urlreq

        from backend.anchorhop import core

        solo = yaml.safe_load(r.build_standalone(account, quic_reject=True))
        self.assertIn(r.QUIC_REJECT, solo["rules"])

        original = sample()
        original["rules"] = [
            "IP-CIDR,198.51.100.10/32,DIRECT,no-resolve",
            "DOMAIN-SUFFIX,cn-demo.example.org,DIRECT",
            "MATCH,DIRECT",
        ]
        sub_rules, _, _, _ = r.routes(original, static_name="总线路选择")
        self.assertIn(
            "AND,((IP-CIDR,198.51.100.10/32,no-resolve),(GEOIP,CN,no-resolve)),DIRECT",
            sub_rules,
        )
        self.assertIn(
            "AND,((DOMAIN-SUFFIX,cn-demo.example.org),(OR,((GEOSITE,cn),(GEOIP,CN,no-resolve)))),DIRECT",
            sub_rules,
        )
        comb = yaml.safe_load(
            r.build_combined(original, account, strategy=1, quic_reject=True)
        )
        self.assertIn(r.QUIC_REJECT, comb["rules"])
        auto = comb["proxy-groups"][-1]
        self.assertFalse(auto["lazy"])
        self.assertTrue(auto["hidden"])
        self.assertEqual(auto["tolerance"], 100)

        info = {
            "upload": 2 * 1024**3,
            "download": 8 * 1024**3,
            "total": 100 * 1024**3,
            "expire": 1830211200,
        }
        hdr = src.format_userinfo(info)
        self.assertEqual(src.parse_userinfo_header(hdr), info)
        self.assertIn("10.0 GB / 100.0 GB", src.userinfo_summary(info))

        url, done, thread = core.serve(b"mode: rule\n", "TestProfile", userinfo=hdr)
        try:
            with urlreq.urlopen(url, timeout=3) as resp:
                self.assertEqual(resp.headers.get("Subscription-Userinfo"), hdr)
            self.assertTrue(done.wait(2))
        finally:
            thread.join(2)

        with (
            patch.object(l, "metadata", return_value={"kind": "combined", "roles": {}}),
            patch.object(net, "ready", side_effect=ValueError("本机控制器未开启。")),
            patch.object(net, "control_info", return_value=(None, "")),
            patch.object(net, "environment", return_value="test"),
        ):
            lines, ok, _ = net.health("", "")
            self.assertFalse(ok)
            self.assertIn("控制器设置", lines[1])

    def test_v130_qr_and_lan_mobile_handoff(self):
        import sys

        from backend.anchorhop import lan, qr

        # Pure-Python ISO/IEC 18004 QR encoder across multiple versions
        for payload in (
            "hello",
            "http://192.168.1.4:54321/AbCdEf123456/AnchorHop.yaml",
            "flclash://install-config?url=http%3A%2F%2F192.168.1.4%3A54321%2FAbCdEf%2FA.yaml&name=AnchorHop",
            "x" * 240,
        ):
            m = qr.encode(payload)
            self.assertEqual(len(m), len(m[0]))
            self.assertTrue(qr.render_png(payload).startswith(b"\x89PNG"))

        # mobile_yaml strips Windows .exe process rules but keeps domain/GEOSITE rules
        raw = r.build_combined(
            sample(),
            account,
            enable_scenes=True,
            rows=[
                ["PROCESS-NAME", "chrome.exe", "STATIC"],
                ["PAIR", "msedge.exe|example.org", "DIRECT"],
                ["DOMAIN-SUFFIX", "example.org", "STATIC"],
            ],
        )
        mob = yaml.safe_load(lan.mobile_yaml(raw))
        self.assertNotIn(
            "PROCESS-NAME,chrome.exe",
            mob["rule-providers"]["AnchorHop-app-STATIC"]["payload"],
        )
        self.assertEqual(
            mob["rule-providers"]["AnchorHop-app-STATIC"]["payload"],
            ["DOMAIN,anchorhop-empty-set.invalid"],
        )
        self.assertIn(
            "DOMAIN-SUFFIX,example.org",
            mob["rule-providers"]["AnchorHop-suffix-STATIC"]["payload"],
        )
        self.assertIn(
            f"GEOSITE,google,{mob['x-anchorhop']['roles']['static_chain']}",
            mob["rules"],
        )

        # LanShare refuses non-private / loopback hosts
        for bad_ip in ("127.0.0.1", "8.8.8.8", "0.0.0.0", "not-an-ip"):
            with self.assertRaises(r.Problem):
                lan.LanShare("mode: rule\n", "Demo", bad_ip)

        # Live one-shot LAN HTTP handoff test using real local LAN IP if available
        cands = lan.lan_candidates()
        if cands:
            _, host_ip = cands[0]
            share = lan.LanShare(
                "mode: rule\n",
                "MobileDemo",
                host_ip,
                timeout=30,
                userinfo="upload=1; download=2; total=10; expire=1830211200",
                allowed_ips=[host_ip],
            )
            try:
                self.assertIn(host_ip, share.url)
                self.assertTrue(share.deeplink.startswith("flclash://install-config?url="))
                # HEAD probe does not burn the one-shot token
                c = http.HTTPConnection(host_ip, share.port, timeout=3)
                try:
                    c.request("HEAD", share.path)
                    rh = c.getresponse()
                    rh.read()
                    self.assertEqual(rh.status, 200)
                    self.assertEqual(rh.getheader("Cache-Control"), "no-store")
                    self.assertFalse(share.done.is_set())
                finally:
                    c.close()
                # Origin header is rejected
                c = http.HTTPConnection(host_ip, share.port, timeout=3)
                try:
                    c.request("GET", share.path, headers={"Origin": "https://evil.invalid"})
                    ro = c.getresponse()
                    ro.read()
                    self.assertEqual(ro.status, 404)
                    self.assertFalse(share.done.is_set())
                finally:
                    c.close()
                # First GET succeeds (supports query params + up to max_fetches retries)
                c = http.HTTPConnection(host_ip, share.port, timeout=3)
                try:
                    c.request("GET", share.path + "?flag=clash")
                    rg = c.getresponse()
                    body = rg.read()
                    self.assertEqual(rg.status, 200)
                    self.assertEqual(body, b"mode: rule\n")
                    self.assertEqual(
                        rg.getheader("Subscription-Userinfo"),
                        "upload=1; download=2; total=10; expire=1830211200",
                    )
                finally:
                    c.close()
                self.assertEqual(share.fetch_count, 1)
                self.assertTrue(share.fetched_by)
            finally:
                share.stop()

        # Firewall status parser handles both English and Chinese netsh output
        fake_en = subprocess.CompletedProcess(
            ["netsh"],
            0,
            stdout=(
                "Rule Name: AnchorHop LAN QR Import\n"
                "Enabled: Yes\n"
                "Direction: In\n"
                "Protocol: TCP\n"
                f"Program: {Path(sys.executable).resolve()}\n"
                "Action: Allow\n"
            ),
            stderr="",
        )
        with patch.object(lan.subprocess, "run", return_value=fake_en):
            ok_fw, msg_fw = lan.firewall_status(sys.executable)
            self.assertTrue(ok_fw)
            self.assertIn("放行", msg_fw)
        fake_zh = subprocess.CompletedProcess(
            ["netsh"],
            0,
            stdout=(
                "规则名称: AnchorHop LAN QR Import\n"
                "已启用: 是\n"
                "方向: 入\n"
                "协议: TCP\n"
                f"程序: {Path(sys.executable).resolve()}\n"
                "操作: 允许\n"
            ).encode("utf-8"),
            stderr=b"",
        )
        with patch.object(lan.subprocess, "run", return_value=fake_zh):
            ok_zh, _ = lan.firewall_status(sys.executable)
            self.assertTrue(ok_zh)
        fake_miss = subprocess.CompletedProcess(["netsh"], 1, stdout=b"", stderr=b"")
        with patch.object(lan.subprocess, "run", return_value=fake_miss):
            ok_fw2, _ = lan.firewall_status(sys.executable)
            self.assertFalse(ok_fw2)

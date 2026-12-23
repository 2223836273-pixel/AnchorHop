import http.client
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from backend.anchorhop import (
    control,
    core,
    dashboard,
    identity,
    live,
    repair,
    rules,
    services,
    shortcuts,
    transfer,
)

ROOT = Path(__file__).resolve().parents[1]


class Services(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_original_core_in_subprocess(self):
        subprocess.run(
            [sys.executable, "-B", "-m", "tests.regression"],
            cwd=ROOT,
            timeout=45,
            check=True,
        )

    def test_demo(self):
        with (
            patch.object(services, "live", side_effect=AssertionError),
            patch.object(services, "readrows", side_effect=AssertionError),
        ):
            session = services.Session(demo=True)
            self.assertTrue(session.overview()["demo"])
            with self.assertRaises(rules.Problem):
                session.update([], ("DOMAIN", "example.org"), "DIRECT")

    def test_preset(self):
        value = dict(version=1, theme="dark", language="zh-CN", landing="overview")
        raw = services.encode_preset(value)
        self.assertEqual(services.preview(raw), value)
        for bad in [
            b"{}",
            b"[]",
            b"{",
            b"x" * 2050,
            b'{"a":0,"a":1}',
            *[
                json.dumps(dict(value, **extra)).encode()
                for extra in [
                    dict(version=True),
                    dict(secret="x"),
                    dict(language=["en"]),
                    dict(theme="https://example.org"),
                ]
            ],
        ]:
            with self.assertRaises(rules.Problem):
                services.preview(bad)
        with patch.object(services, "BASE", self.dir):
            with self.assertRaises(rules.Problem):
                services.import_preset(
                    raw, confirmed_preview=dict(value, theme="light")
                )
            self.assertFalse(list(self.dir.iterdir()))
            services.import_preset(raw, confirmed_preview=value)
            self.assertEqual((self.dir / "preset.json").read_bytes(), raw)

    def test_loopback(self):
        url, done, thread = core.serve(b"sample", "preview", timeout=3)
        u = urlsplit(url)
        self.assertEqual(u.hostname, "127.0.0.1")

        def get(path, **headers):
            c = http.client.HTTPConnection(u.hostname, u.port, timeout=2)
            try:
                c.request("GET", path, headers=headers)
                r = c.getresponse()
                return r.status, r.read(), r.getheader("Cache-Control")
            finally:
                c.close()

        for path, h in [
            ("/", {}),
            (u.path, {"Origin": "null"}),
            (u.path, {"Host": "example.invalid"}),
        ]:
            self.assertEqual(get(path, **h)[0], 404)
            self.assertFalse(done.is_set())
        self.assertEqual(get(u.path), (200, b"sample", "no-store"))
        thread.join(2)
        self.assertTrue(done.is_set() and not thread.is_alive())
        with self.assertRaises(OSError):
            get(u.path)

    def test_expiry(self):
        _, done, t = core.serve(b"x", "sample", timeout=0.1)
        t.join(2)
        self.assertFalse(done.is_set() or t.is_alive())
        with self.assertRaises(rules.Problem):
            core.serve(b"x", "bad\r\nheader")

    def test_invalid_input(self):
        for u in [
            "http://example.org",
            "https://u:p@example.org",
            "https://example.org/#x",
            "https://[",
            "https://host:99999",
            "file:///profile",
        ]:
            with self.assertRaises(rules.Problem):
                rules.download(u)
        for x in ["127.0.0.1:65536:a:b", "wrong", "http://x@bad"]:
            with self.assertRaises(ValueError):
                transfer.smart(x)
        for row in [
            ["PROCESS-NAME", "a/b.exe", "STATIC"],
            ["DOMAIN", "*.example.org", "DIRECT"],
            ["DOMAIN", "example.org", "other"],
        ]:
            with self.assertRaises(rules.Problem):
                live.check_rows([row])

    def test_links(self):
        exe = self.dir / "演示 程序.exe"
        exe.touch()
        link = self.dir / "中文 快捷方式.lnk"
        shortcuts._write(link, exe)
        self.assertTrue(shortcuts._owned(link))
        for f in (exe, link):
            self.assertEqual(identity.resolve_file(f)[0], exe.name)
        launcher = self.dir / "launcher.exe"
        launcher.touch()
        with self.assertRaises(rules.Problem):
            identity.resolve_file(launcher)
        self.assertTrue(live.apps())
        self.assertTrue(identity.icon_png(sys.executable).startswith(b"\x89PNG"))

    def test_shell_ownership(self):
        self.assertTrue(shortcuts.known_folder().is_absolute())
        self.assertTrue(shortcuts.known_folder(True).is_absolute())
        with (
            patch.object(shortcuts, "known_folder", return_value=self.dir),
            patch.object(sys, "executable", str(self.dir / "AnchorHop.exe")),
        ):
            Path(sys.executable).touch()
            with self.assertRaises(ValueError):
                shortcuts.manage("create")
            with (
                patch.object(
                    tempfile, "gettempdir", return_value=str(self.dir / "excluded")
                ),
                patch.dict(os.environ, TEMP="", TMP=""),
            ):
                p = shortcuts.manage("create")
                self.assertTrue(shortcuts._owned(p))
                shortcuts.manage("repair")
                shortcuts.manage("remove")
                self.assertFalse(p.exists())
                p.write_bytes(b"foreign")
                with self.assertRaises(Exception):
                    shortcuts.manage("remove")
                self.assertEqual(p.read_bytes(), b"foreign")

    def test_repair(self):
        old = {("1", "old"), ("2", "old")}
        with (
            patch.object(repair, "ready", return_value=(1234, {})),
            patch.object(
                repair, "capture", side_effect=[{("2", "old"), ("1", "new")}, set()]
            ),
            patch.object(repair, "close_one", return_value=True) as close,
        ):
            repair.disconnect([], old)
            close.assert_called_once_with("2", repair.HOME)
        self.assertEqual(
            repair.change_targets([], [["DOMAIN", "example.org", "DIRECT"]]),
            [("DOMAIN", "example.org")],
        )

    def test_controller(self):
        with patch.object(control, "is_open", return_value=False):
            control.prepare(self.dir)
            port, secret = control.control_info(self.dir)
            self.assertTrue(port and secret)
            self.assertFalse(control.options(self.dir)["external-controller-cors"])
            with (
                patch.object(control.http.client, "HTTPConnection") as c,
                patch.object(control, "port_app", return_value="unknown.exe"),
            ):
                with self.assertRaises(ValueError):
                    control.read_api("/configs", self.dir)
                c.return_value.request.assert_not_called()
        self.assertIsNone(control.local_port("0.0.0.0:9090"))

    def test_controller_readback_rollback(self):
        p = self.dir / "shared_preferences.json"
        p.write_bytes(b"{}")
        with (
            patch.object(control, "is_open", return_value=False),
            patch.object(control, "control_info", return_value=(None, "")),
        ):
            with self.assertRaises(rules.Problem):
                control.prepare(self.dir)
        self.assertEqual(p.read_bytes(), b"{}")

    def test_subscription(self):
        import yaml

        source = {
            "proxies": [{"type": "http", "server": "example.invalid"}],
            "rules": [
                "DOMAIN,example.org,REJECT",
                "RULE-SET,list,other",
                "MATCH,other",
            ],
            "rule-providers": {
                "list": {
                    "type": "http",
                    "url": "https://example.invalid/rules",
                    "behavior": "domain",
                }
            },
        }
        account = ["https://example.invalid/sub", "192.0.2.3", "9000", "demo", "pass"]
        result, _ = rules.build(account, fetch=lambda url: yaml.safe_dump(source))
        self.assertEqual(rules.restore(result), account)
        self.assertIn("DOMAIN,example.org,REJECT", yaml.safe_load(result)["rules"])
        self.assertIn("list", yaml.safe_load(result)["rule-providers"])
        with self.assertRaises(rules.FetchProblem):
            rules.parse_sub("<html>bad</html>")

    def test_monitor(self):
        sample = {
            "connections": [
                {
                    "id": "1",
                    "chains": ["DIRECT"],
                    "metadata": {"host": "Example.org", "process": "example.exe"},
                    "upload": 3,
                    "download": 9,
                }
            ]
        }
        rows = dashboard.from_live(sample)
        self.assertEqual(dashboard.group(rows, 0)[0][3], 12)
        meter = control.Meter()
        meter.change(sample, 1)
        sample["connections"][0]["upload"] = 7
        self.assertEqual(meter.change(sample, 3)[0]["1"], (2, 0))

    def test_custom_naming(self):
        import yaml

        account = ["https://example.invalid/sub", "192.0.2.8", "1080", "demo", "pass"]
        custom = {
            "profile": "办公专线",
            "static": "独享出口",
            "relay": "第一跳中转",
            "auto": "自动优选",
            "provider": "主节点池",
        }
        raw, _ = rules.build(account, None, "socks5", 1, "剩余|到期", "", names=custom)
        obj = yaml.safe_load(raw)
        self.assertEqual(obj["proxies"][0]["name"], "独享出口")
        self.assertEqual(obj["proxies"][0]["dialer-proxy"], "第一跳中转")
        self.assertIn("主节点池", obj["proxy-providers"])
        self.assertEqual(obj["proxy-groups"][0]["name"], "第一跳中转")
        self.assertEqual(obj["proxy-groups"][1]["name"], "自动优选")
        self.assertEqual(obj["rules"][-1], "MATCH,独享出口")

        attached = live.attach(obj, [["DOMAIN", "example.org", "STATIC"]])
        attached_obj = yaml.safe_load(attached)
        self.assertTrue(live.linked(attached_obj))
        self.assertIn("RULE-SET,AnchorHop-exact-STATIC,独享出口", attached_obj["rules"])
        self.assertIn("RULE-SET,AnchorHop-exact-RELAY,第一跳中转", attached_obj["rules"])
        self.assertEqual(
            dashboard.route(["独享出口"], names=rules.profile_names(attached_obj)), "J"
        )
        self.assertEqual(
            dashboard.route(["第一跳中转"], names=rules.profile_names(attached_obj)), "R"
        )

        rec_acc, proto, strat, flt, man, rec_names = rules.restore_detail(
            attached, fallback_profile="办公专线"
        )
        self.assertEqual(rec_acc, account)
        self.assertEqual((proto, strat, flt, man), ("socks5", 1, "剩余|到期", ""))
        self.assertEqual(rec_names, custom)

        # File storage with readable profile name & non-overwriting duplicate handling
        with patch.object(core, "BASE", self.dir):
            p1 = core.store_yaml(attached, profile_name="办公专线")
            p2 = core.store_yaml(attached, profile_name="办公专线")
            self.assertEqual(p1.name, "办公专线.yaml")
            self.assertNotEqual(p1, p2)
            self.assertTrue(p2.name.startswith("办公专线-"))

        # UTF-8 profile title over loopback serve
        url, done, thread = core.serve(b"cfg", "办公专线", timeout=3)
        u = urlsplit(url)
        c = http.client.HTTPConnection(u.hostname, u.port, timeout=2)
        try:
            c.request("GET", u.path)
            r = c.getresponse()
            cd = r.getheader("Content-Disposition")
            self.assertEqual(r.status, 200)
            self.assertIn("filename*=UTF-8''", cd)
        finally:
            c.close()
        thread.join(2)
        self.assertTrue(done.is_set())

        # Validation rejects collisions, reserved words, commas, invalid filename chars
        for bad in [
            dict(custom, static="第一跳中转"),
            dict(custom, static="DIRECT"),
            dict(custom, relay="a,b"),
            dict(custom, profile="bad/name"),
        ]:
            with self.assertRaises(rules.Problem):
                rules.normalize_names(bad)

        # Encrypted migration supports custom names
        pack = dict(
            account=account,
            rules=[["DOMAIN", "example.org", "STATIC"]],
            options=["socks5", 0, "剩余", ""],
            sites=["https://example.org", ""],
            aliases={},
            preset=0,
            names=custom,
        )
        blob = transfer.seal(pack, "strong-pass-123")
        self.assertEqual(transfer.unseal(blob, "strong-pass-123")["names"], custom)

    def test_scan(self):
        for p in (ROOT / "backend").rglob("*.py"):
            src = p.read_text("utf-8-sig")
            for token in [
                "tk" + "inter",
                "Image" + "Tk",
                chr(67) + chr(89),
                "\u673a\u573a",
                "\u65e5\u672c",
                "con" + "gyu",
                "ARUN_PUBLIC_" + "HOMEPAGES",
                "setup" + ".exe",
                "sys." + "executable,",
            ]:
                self.assertNotIn(token, src, p.name)
        self.assertFalse(any(x in sys.modules for x in ("tkinter", "PIL.ImageTk")))
        self.assertFalse(list((ROOT / "backend").rglob("*.exe")))

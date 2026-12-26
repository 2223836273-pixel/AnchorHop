import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.anchorhop.troubleshoot import elevated, watcher
from backend.anchorhop.troubleshoot.models import Blocked, Status
from backend.anchorhop.troubleshoot.profiles import (
    bg_keepalive as bg,
    conflict_procs as cp,
    proxy_stability as ps,
    tcp_ports as tp,
)


class V160DoctorTests(unittest.TestCase):
    def test_elevated_whitelists(self):
        self.assertIn("clash_verge_service", elevated.STOPPABLE_SERVICES)
        with self.assertRaises(Blocked):
            elevated.set_service_startup("FlClashHelperService", "Manual", stop=True)
        with self.assertRaises(Blocked):
            elevated.set_service_startup("clash_verge_service", "Boot")
        with self.assertRaises(Blocked):
            elevated.set_dynamic_port_tcp(500, 50000)
        with self.assertRaises(Blocked):
            elevated.set_dynamic_port_tcp(40000, 30000)
        with self.assertRaises(Blocked):
            elevated.set_nic_power_saving("Eth; calc", {"*EEE": "0"})
        with self.assertRaises(Blocked):
            elevated.set_nic_power_saving("Eth", {"BadKey": "0"})

    def test_conflict_autostart_plan_execute_and_undo(self):
        auto_svcs = [
            dict(
                kind="service",
                family="Clash Verge",
                name="clash_verge_service",
                start_type="Automatic",
                was_running=True,
            )
        ]
        auto_tasks = [dict(kind="task", name="Clash Verge", enabled=True)]
        calls = []
        with (
            patch.object(cp, "discover_autostart", return_value=(auto_svcs, auto_tasks)),
            patch.object(
                cp.elevated,
                "set_service_startup",
                side_effect=lambda *a, **kw: calls.append(("svc", a, kw)),
            ),
            patch.object(
                cp,
                "_set_task_enabled",
                side_effect=lambda n, en: calls.append(("task", n, en)),
            ),
            patch.object(cp, "_append_log"),
        ):
            op = cp.plan({"action": "disable_autostart"})
            self.assertTrue(op.action.requires_admin)
            self.assertEqual(len(op.diffs), 2)
            op.execute(op.effect)
            self.assertEqual(calls[0], ("svc", ("clash_verge_service", "Manual"), {"stop": True}))
            self.assertEqual(calls[1], ("task", "Clash Verge", False))
            op.undo(op.effect)
            self.assertEqual(calls[2], ("svc", ("clash_verge_service", "Automatic"), {"start": True}))
            self.assertEqual(calls[3], ("task", "Clash Verge", True))

    def test_proxy_stability_switch_auto_and_revert_on_fail(self):
        fake_d = dict(
            relay_group="订阅节点",
            relay_now="Node-A",
            auto_group="自动选节点",
            auto_now="Node-B",
            auto_type="fallback",
            auto_lazy=False,
            pinned_had_timeout=True,
            total_nodes=10,
            alive_nodes=9,
            timeout_nodes=1,
            proxy_dns=[],
            default_dns=["223.5.5.5", "8.8.8.8"],
            has_overseas_default=True,
            mtu=9000,
            override_mtu=9000,
            ka_idle=15,
            ka_interval=30,
            ka_disabled=False,
            fl_dropout=100,
            eth_dropout=0,
        )
        with patch.object(ps, "discover", return_value=fake_d):
            item = ps.diagnose()
            self.assertEqual(item.status, Status.WARN)
            keys = [a.key for a in item.actions]
            self.assertEqual(keys, ["switch_auto", "upgrade_auto", "fix_dns", "fix_mtu"])
            self.assertNotIn("fix_keepalive", keys)

        # Probe failure triggers automatic revert to Node-A
        switched = []
        with (
            patch.object(ps, "discover", return_value=fake_d),
            patch.object(ps, "_controller_info", return_value=("http://127.0.0.1:9090", "", 7890)),
            patch.object(ps, "_set_group_proxy", side_effect=lambda g, n: switched.append((g, n))),
            patch.object(ps.ls, "probe", return_value=(False, "超时")),
        ):
            op = ps.plan({"action": "switch_auto"})
            with self.assertRaises(Blocked):
                op.execute(op.effect)
            self.assertEqual(switched, [("订阅节点", "自动选节点"), ("订阅节点", "Node-A")])

        # Probe success & undo
        switched.clear()
        with (
            patch.object(ps, "discover", return_value=fake_d),
            patch.object(ps, "_controller_info", return_value=("http://127.0.0.1:9090", "", 7890)),
            patch.object(ps, "_set_group_proxy", side_effect=lambda g, n: switched.append((g, n))),
            patch.object(ps.ls, "probe", return_value=(True, "HTTP 204")),
        ):
            op = ps.plan({"action": "switch_auto"})
            op.execute(op.effect)
            op.undo(op.effect)
            self.assertEqual(switched, [("订阅节点", "自动选节点"), ("订阅节点", "Node-A")])

    def test_proxy_stability_pref_edits(self):
        with tempfile.TemporaryDirectory() as td:
            pref = Path(td).resolve() / "shared_preferences.json"
            settings = {
                "patchClashConfig": {
                    "dns": {
                        "proxy-server-nameserver": [],
                        "default-nameserver": ["114.114.114.114", "8.8.8.8", "1.0.0.1"],
                    },
                    "tun": {"mtu": 9000},
                    "tun-override": {"mtu": 9000},
                    "keep-alive-idle": 15,
                    "keep-alive-interval": 30,
                    "disable-keep-alive": False,
                }
            }
            top = {"flutter.config": json.dumps(settings)}
            raw = json.dumps(top).encode()
            pref.write_bytes(raw)

            def fake_read():
                b = pref.read_bytes()
                t = json.loads(b)
                s = json.loads(t["flutter.config"])
                return pref, b, t, s, s["patchClashConfig"]

            with (
                patch.object(ps.tun.control, "read_pref", side_effect=fake_read),
                patch.object(ps, "discover", return_value={}),
            ):
                op_dns = ps.plan({"action": "fix_dns"})
                new_s = json.loads(json.loads(op_dns.edits[0].after)["flutter.config"])
                self.assertEqual(
                    new_s["patchClashConfig"]["dns"]["proxy-server-nameserver"],
                    ps.DOMESTIC_PROXY_DNS,
                )
                self.assertNotIn("8.8.8.8", new_s["patchClashConfig"]["dns"]["default-nameserver"])

                op_mtu = ps.plan({"action": "fix_mtu"})
                new_s2 = json.loads(json.loads(op_mtu.edits[0].after)["flutter.config"])
                self.assertEqual(new_s2["patchClashConfig"]["tun"]["mtu"], 1500)
                self.assertEqual(new_s2["patchClashConfig"]["tun-override"]["mtu"], 1500)

                with self.assertRaises(Blocked):
                    ps.plan({"action": "fix_keepalive"})

    def test_proxy_stability_upgrade_auto_url_test(self):
        import yaml

        with tempfile.TemporaryDirectory() as td:
            yp = Path(td).resolve() / "12345.yaml"
            raw = (
                "# AnchorHop-5 live\n"
                "mode: rule\n"
                "proxy-groups:\n"
                "- name: 自动选节点\n"
                "  type: fallback\n"
                "  lazy: false\n"
                "  proxies: [A, B]\n"
            )
            yp.write_text(raw, encoding="utf-8")
            with (
                patch.object(ps.live, "source_info", return_value=(yp, "rule")),
                patch.object(ps, "discover", return_value={}),
            ):
                op = ps.plan({"action": "upgrade_auto"})
                self.assertEqual(len(op.edits), 1)
                parsed = yaml.safe_load(op.edits[0].after.decode("utf-8"))
                g = parsed["proxy-groups"][0]
                self.assertEqual(g["type"], "url-test")
                self.assertEqual(g["tolerance"], 80)
                self.assertTrue(g["lazy"])

    def test_tcp_ports_parse_and_plan(self):
        en = "Protocol tcp Dynamic Port Range\n---\nStart Port      : 1024\nNumber of Ports : 13977\n"
        zh = "协议 tcp 动态端口范围\n---\n启动端口        : 49152\n端口数          : 16384\n"
        self.assertEqual(tp.parse_dynamic_port_output(en), (1024, 13977))
        self.assertEqual(tp.parse_dynamic_port_output(zh), (49152, 16384))

        d = dict(start=1024, num=13977, time_wait=120, alerts_24h=0, alerts_7d=4)
        calls = []
        with (
            patch.object(tp, "discover", return_value=d),
            patch.object(
                tp.elevated,
                "set_dynamic_port_tcp",
                side_effect=lambda s, n: calls.append((s, n)),
            ),
            patch.object(tp, "read_dynamic_port_tcp", side_effect=[(10000, 50000), (1024, 13977)]),
        ):
            item = tp.diagnose()
            self.assertEqual(item.status, Status.WARN)
            op = tp.plan({"action": "expand_ports"})
            op.execute(op.effect)
            self.assertEqual(op.verify().status, Status.OK)
            op.undo(op.effect)
            self.assertEqual(calls, [(10000, 50000), (1024, 13977)])

        # Regression: already expanded to 50000 with historical 7d alerts -> OK & no expand button
        d_done = dict(start=10000, num=50000, time_wait=80, alerts_24h=0, alerts_7d=4)
        with patch.object(tp, "discover", return_value=d_done):
            item_done = tp.diagnose()
            self.assertEqual(item_done.status, Status.OK)
            self.assertEqual(item_done.actions, [])
            self.assertIn("无需重复扩充", item_done.summary)

    def test_bg_keepalive_diagnose_and_actions(self):
        d = dict(
            ac_standby_sec=1800,
            ac_display_sec=600,
            nic_name="以太网",
            nic_props=[
                dict(DisplayName="节能以太网", DisplayValue="开启", RegistryKeyword="*EEE", RegVal="1")
            ],
            enabled_nic_props=[
                dict(DisplayName="节能以太网", DisplayValue="开启", RegistryKeyword="*EEE", RegVal="1")
            ],
            muse=dict(
                installed=True,
                pfn="Facebook.Muse_8xx8rvfyw5nnt",
                disabled=True,
                raw_disabled=True,
                raw_disabled_by_user=True,
                parked_hits=3,
            ),
        )
        calls = []
        with (
            patch.object(bg, "discover", return_value=d),
            patch.object(bg, "_set_ac_standby_minutes", side_effect=lambda m: calls.append(("sleep", m))),
            patch.object(bg, "_set_muse_bg_reg", side_effect=lambda *a: calls.append(("bg", a))),
            patch.object(bg.elevated, "set_nic_power_saving", side_effect=lambda n, p: calls.append(("nic", n, p))),
        ):
            item = bg.diagnose()
            self.assertEqual(item.status, Status.WARN)
            self.assertEqual([a.key for a in item.actions], ["fix_sleep", "fix_bg_perm", "fix_nic_power"])

            op1 = bg.plan({"action": "fix_sleep"})
            op1.execute(op1.effect)
            op1.undo(op1.effect)

            op2 = bg.plan({"action": "fix_bg_perm"})
            op2.execute(op2.effect)
            op2.undo(op2.effect)

            op3 = bg.plan({"action": "fix_nic_power"})
            op3.execute(op3.effect)
            op3.undo(op3.effect)

        self.assertEqual(
            calls,
            [
                ("sleep", 0),
                ("sleep", 30),
                ("bg", ("Facebook.Muse_8xx8rvfyw5nnt", False, False)),
                ("bg", ("Facebook.Muse_8xx8rvfyw5nnt", True, True)),
                ("nic", "以太网", {"*EEE": "0"}),
                ("nic", "以太网", {"*EEE": "1"}),
            ],
        )


    def test_jitter_watcher_classify_and_demo_loop(self):
        ok, v = watcher.classify_sample(
            {"cn_ok": True, "proxy_7890_ok": True, "tun_ok": True, "nodes_alive": 40, "nodes_total": 45},
            prev_alive=42,
        )
        self.assertFalse(ok)
        self.assertEqual(v, "正常")

        bad1, v1 = watcher.classify_sample(
            {"cn_ok": True, "proxy_7890_ok": False, "tun_ok": False, "sys_events": {"4227": 1}}
        )
        self.assertTrue(bad1)
        self.assertIn("4227", v1)

        bad2, v2 = watcher.classify_sample(
            {"cn_ok": True, "proxy_7890_ok": True, "tun_ok": True, "nodes_alive": 10, "nodes_total": 45},
            prev_alive=42,
        )
        self.assertTrue(bad2)
        self.assertIn("大面积", v2)

        bad3, v3 = watcher.classify_sample(
            {"cn_ok": False, "proxy_7890_ok": False, "tun_ok": False}
        )
        self.assertTrue(bad3)
        self.assertIn("公司网", v3)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "net-watch.jsonl"
            watcher.append_record({"ts": "2026-12-26T00:00:00Z", "verdict": "正常"}, path=p)
            self.assertTrue(p.is_file())
            self.assertEqual(len(p.read_text("utf-8").splitlines()), 1)

        w = watcher.JitterWatcher(demo=True)
        w.start()
        import time

        deadline = time.monotonic() + 2.0
        while w.samples_count == 0 and time.monotonic() < deadline:
            time.sleep(0.05)
        w.stop()
        self.assertGreaterEqual(w.samples_count, 1)
        self.assertFalse(w.running)


if __name__ == "__main__":
    unittest.main()

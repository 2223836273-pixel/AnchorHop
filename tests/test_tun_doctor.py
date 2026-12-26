import unittest
from unittest.mock import patch
from backend.anchorhop.troubleshoot import tun as t


class Tun(unittest.TestCase):
    def runtime_case(self, answer, missing=False):
        from types import SimpleNamespace as Bag

        cfg = {"dns": None, "tun": {"enable": True, "device": "Mihomo"}}
        opts = {"dns": {"enhanced-mode": "fake-ip", "fake-ip-range": "198.18.0.1/16"}}
        rows = [t.wr.Route("0.0.0.0/0", 1), t.wr.Route("28.0.0.0/30", 2)]
        if not missing:
            rows.append(t.wr.Route("16.0.0.0/4", 2))
        rows.append(t.wr.Route("198.18.0.0/16", 2))
        adapter = Bag(address="28.0.0.1", family=t.socket.AF_INET)
        with (
            patch.object(t.ls, "config", return_value=cfg),
            patch.object(
                t.control, "read_pref", return_value=(None, None, None, {}, opts)
            ),
            patch.object(t.live, "source_info", return_value=None),
            patch.object(t.psutil, "net_if_addrs", return_value={"Mihomo": [adapter]}),
            patch.object(
                t.psutil, "net_if_stats", return_value={"Mihomo": Bag(isup=True)}
            ),
            patch.object(t.socket, "if_nameindex", return_value=[]),
            patch.object(
                t.wr,
                "interface",
                side_effect=lambda i: ("Mihomo" if i == 2 else "LAN", i),
            ),
            patch.object(t.wr, "routes", return_value=rows),
            patch.object(
                t.wr, "best", return_value=rows[0] if missing else rows[-2]
            ) as best,
            patch.object(
                t.socket, "getaddrinfo", return_value=[(0, 0, 0, "", (answer, 443))]
            ),
            patch.object(t, "stalled", return_value=[]),
            patch.object(t, "paths", return_value=(True, not missing, True)),
        ):
            d = t.discover()
            item = t.diagnose()
            if d["runtime"]:
                best.assert_called_with(answer)
            return d, item

    def test_missing_parent_route(self):
        d, item = self.runtime_case("28.0.0.14", True)
        self.assertEqual(str(d["pool"]), "28.0.0.0/8")
        self.assertTrue(d["runtime"])
        self.assertEqual(item.status, "error")
        self.assertIn("其他接口", item.summary)

    def test_observed_pool_overrides_stale_pref(self):
        d, item = self.runtime_case("28.0.0.14")
        self.assertTrue(d["runtime"])
        self.assertEqual(item.status, "ok")

    def test_configured_sample_without_dns_api(self):
        d, item = self.runtime_case("198.18.0.9")
        self.assertEqual(str(d["pool"]), "198.18.0.0/16")
        self.assertTrue(d["runtime"])
        self.assertEqual(item.status, "ok")

    def test_unrelated_dns(self):
        d, item = self.runtime_case("203.0.113.7")
        self.assertFalse(d["runtime"])
        self.assertEqual(item.status, "unverified")

    def test_secondary_host(self):
        with patch.object(
            t.socket,
            "getaddrinfo",
            side_effect=[OSError(), [(0, 0, 0, "", ("28.0.0.14", 443))]],
        ):
            pool, host, ip = t.observe(["28.0.0.1"], None)
            self.assertEqual(str(pool), "28.0.0.0/8")
            self.assertNotEqual(host, t.HOST)
            self.assertEqual(ip, "28.0.0.14")

    def test_no_arbitrary_public_prefix(self):
        with patch.object(
            t.socket, "getaddrinfo", return_value=[(0, 0, 0, "", ("203.0.113.7", 443))]
        ):
            self.assertIsNone(t.observe(["203.0.113.1"], None))

    def test_matrix(self):
        for args, status in [
            (([], True, True, False, True), "error"),
            (([], False, True, True, True), "ok"),
            (([], False, True, False, True), "warn"),
            (([], False, True, True, False), "warn"),
        ]:
            self.assertEqual(t.classify(*args)[0], status)

    def test_no_default(self):
        with self.assertRaises(t.Blocked):
            t.plan({})

    def test_minimal(self):
        data = dict(
            pool=t.IPv4Network("198.18.0.0/15"),
            interface=(2, 91, []),
            sample_ip="198.18.0.7",
            active=True,
            runtime=True,
            tun={},
        )
        r = t.wr.Route("0.0.0.0/0", 2, "198.18.0.1", 91)
        with (
            patch.object(t, "discover", return_value=data),
            patch.object(t.wr, "best", return_value=t.wr.Route("0.0.0.0/0", 1)),
            patch.object(t.wr, "routes", return_value=[r]),
        ):
            self.assertEqual(t.route_data()["prefix"], "198.18.0.7/32")
            data["tun"]["route-exclude-address"] = ["198.18.0.0/16"]
            with self.assertRaises(t.Blocked):
                t.route_data()

    def test_lease_retest_failure(self):
        data = dict(prefix="198.18.0.7/32", index=2, luid=91, hop="198.18.0.1")
        with (
            patch.object(t, "route_data", return_value=data),
            patch.object(t.elevated, "lease") as create,
            patch.object(t.elevated, "cancel") as cancel,
            patch.object(t.wr, "best", return_value=t.wr.Route("0.0.0.0/0", 1)),
        ):
            op = t.plan(dict(action="lease"))
            with self.assertRaises(t.Blocked):
                op.execute(op.effect)
            create.assert_called_once_with(op.effect)
            cancel.assert_called_once_with(op.effect)

    def test_no_foreign_route_removal(self):
        data = dict(prefix="198.18.0.7/32", index=2, luid=91, hop="198.18.0.1")
        with (
            patch.object(t.wr, "interface", return_value=("test", 91)),
            patch.object(t.wr, "routes", return_value=[t.wr.Route(data["prefix"], 1)]),
            patch.object(t.elevated, "_launch") as launch,
        ):
            with self.assertRaises(t.Blocked):
                t.elevated.lease(data)
            launch.assert_not_called()

    def test_closed(self):
        with (
            patch.object(t.control, "is_open", return_value=True),
            self.assertRaises(t.Blocked),
        ):
            t.closed()

    def test_block_broad(self):
        with self.assertRaises(t.Blocked):
            t.elevated.lease(dict(prefix="16.0.0.0/4", index=0, luid=0, hop="0.0.0.0"))

    def test_null_exclusions_and_missing_pref(self):
        self.assertEqual(t.exclusions({"tun": {"route-exclude-address": None}}), [])
        self.assertEqual(
            t.exclusions({"tun": {"route-exclude-address": ["not-a-cidr", "10.0.0.0/8"]}}),
            [t.IPv4Network("10.0.0.0/8")],
        )
        with (
            patch.object(t.ls, "config", return_value={"tun": {"enable": True}}),
            patch.object(t.control, "read_pref", side_effect=OSError("missing")),
            patch.object(t.live, "source_info", side_effect=OSError("missing")),
            patch.object(t.wr, "routes", return_value=[]),
            patch.object(t.socket, "if_nameindex", return_value=[]),
        ):
            item = t.diagnose()
            self.assertEqual(item.status, "warn")
        with patch.object(
            t.psutil, "net_connections", side_effect=t.psutil.AccessDenied()
        ):
            self.assertEqual(t.stalled(t.IPv4Network("28.0.0.0/8")), ["无权限读取系统连接"])

    def test_gaps_with_stalled_is_error_and_offers_bypass_fix(self):
        self.assertEqual(
            t.classify(["28.0.0.4/30"], False, True, True, True, ["ChatGPT.exe (PID 1)"])[0],
            "error",
        )
        self.assertEqual(
            t.classify(["28.0.0.4/30"], False, True, True, True, ["无权限读取系统连接"])[0],
            "warn",
        )
        settings = {"networkProps": {"bypassPrivateRoute": True}}

        def fake_pref(change):
            change(settings, {})
            return "edit"

        with (
            patch.object(t, "discover", return_value=dict(bypass=True)),
            patch.object(t, "preferences", side_effect=fake_pref),
        ):
            op = t.plan({"action": "bypass"})
            self.assertEqual(op.action.key, "bypass")
            self.assertIn("bypassPrivateRoute=true", op.diffs[0].old)
            self.assertFalse(settings["networkProps"]["bypassPrivateRoute"])

    def test_proxy_probe_204_fallback(self):
        with (
            patch.object(t.ls, "candidates", return_value=[dict(port=7890)]),
            patch.object(t.ls, "tcp", return_value=True),
            patch.object(
                t.ls,
                "probe",
                side_effect=[(False, "连接超时"), (True, "HTTP 204")],
            ) as probe,
        ):
            real, domain, proxy, note = t.paths()
            self.assertEqual((real, domain, proxy, note), (True, True, True, "HTTP 204"))
            self.assertEqual(probe.call_count, 2)

    def test_p2_dead_tunnels_and_port_exhaustion(self):
        from types import SimpleNamespace as Bag

        stats = {
            "UU": Bag(isup=True),
            "FlClash": Bag(isup=True),
            "以太网": Bag(isup=True),
        }
        io = {
            "UU": Bag(bytes_sent=4096, bytes_recv=0),
            "FlClash": Bag(bytes_sent=8192, bytes_recv=12000),
            "以太网": Bag(bytes_sent=100, bytes_recv=0),
        }
        with (
            patch.object(t.psutil, "net_if_stats", return_value=stats),
            patch.object(t.psutil, "net_io_counters", return_value=io),
        ):
            dead = t.dead_tunnels()
            self.assertEqual(len(dead), 1)
            self.assertIn("UU", dead[0])

        with (
            patch.object(t.subprocess, "check_output", return_value=b"Event[0]:\nEvent[1]:\n"),
            patch.object(t.Path, "is_file", return_value=True) if hasattr(t, "Path") else patch("pathlib.Path.is_file", return_value=True),
        ):
            self.assertEqual(t.port_exhaustion_24h(), 2)

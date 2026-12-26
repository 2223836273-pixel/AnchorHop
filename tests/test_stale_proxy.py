import unittest
from unittest.mock import patch

from backend.anchorhop.troubleshoot import win_proxy as wp
from backend.anchorhop.troubleshoot.models import Blocked, Status
from backend.anchorhop.troubleshoot.profiles import stale_proxy as sp


class StaleProxy(unittest.TestCase):
    def test_parse_endpoints(self):
        eps, local = wp.parse_proxy_endpoints("127.0.0.1:7890")
        self.assertEqual(eps, [("127.0.0.1", 7890)])
        self.assertTrue(local)

        eps, local = wp.parse_proxy_endpoints(
            "http=127.0.0.1:7890;https=localhost:7891;socks=[::1]:7892"
        )
        self.assertEqual(len(eps), 3)
        self.assertTrue(local)

        eps, local = wp.parse_proxy_endpoints("proxy.corp.example:8080")
        self.assertFalse(local)

        eps, local = wp.parse_proxy_endpoints("http=127.0.0.1:7890;https=10.0.0.2:8080")
        self.assertFalse(local)

        eps, local = wp.parse_proxy_endpoints("")
        self.assertEqual((eps, local), ([], False))

    def test_skip_pac_and_remote(self):
        with patch.object(
            wp,
            "settings",
            return_value=dict(enabled=True, server="127.0.0.1:7897", pac="http://pac.local/p.pac"),
        ):
            item = sp.diagnose()
            self.assertEqual(item.status, Status.OK)
            self.assertEqual(item.actions, [])

        with patch.object(
            wp,
            "settings",
            return_value=dict(enabled=True, server="corp.proxy.invalid:8080", pac=""),
        ):
            item = sp.diagnose()
            self.assertEqual(item.status, Status.OK)
            self.assertEqual(item.actions, [])

    def test_residual_and_dead_and_live(self):
        # 1. ProxyEnable=0 but ProxyServer left behind
        with (
            patch.object(
                wp,
                "settings",
                return_value=dict(enabled=False, server="127.0.0.1:7890", pac=""),
            ),
            patch.object(sp, "listening_ports", return_value={7890}),
        ):
            item = sp.diagnose()
            self.assertEqual(item.status, Status.WARN)
            self.assertEqual([a.key for a in item.actions], ["clear_stale"])

        # 2. ProxyEnable=1 pointing to dead loopback port
        with (
            patch.object(
                wp,
                "settings",
                return_value=dict(enabled=True, server="127.0.0.1:7897", pac=""),
            ),
            patch.object(sp, "listening_ports", return_value={7890}),
        ):
            item = sp.diagnose()
            self.assertEqual(item.status, Status.ERROR)
            self.assertEqual([a.key for a in item.actions], ["clear_stale"])

        # 3. ProxyEnable=1 pointing to live listening port
        with (
            patch.object(
                wp,
                "settings",
                return_value=dict(enabled=True, server="127.0.0.1:7890", pac=""),
            ),
            patch.object(sp, "listening_ports", return_value={7890}),
        ):
            item = sp.diagnose()
            self.assertEqual(item.status, Status.OK)
            self.assertEqual(item.actions, [])

    def test_plan_apply_and_rollback(self):
        state = dict(enabled=True, server="127.0.0.1:7897", pac="")

        def fake_apply(effect, restore=False):
            expected = effect["after"] if restore else effect["before"]
            target = effect["before"] if restore else effect["after"]
            if state != expected:
                raise Blocked("changed")
            state.update(target)

        with (
            patch.object(wp, "settings", side_effect=lambda: dict(state)),
            patch.object(sp, "listening_ports", return_value=set()),
            patch.object(wp, "apply_stale", side_effect=fake_apply),
        ):
            op = sp.plan({})
            self.assertEqual(len(op.diffs), 2)
            op.guard()
            op.execute(op.effect)
            self.assertEqual(state, dict(enabled=False, server="", pac=""))
            self.assertEqual(op.verify().status, Status.OK)
            sp.undo(op.effect)
            self.assertEqual(state, dict(enabled=True, server="127.0.0.1:7897", pac=""))

    def test_wininet_uses_39_and_37(self):
        calls = []

        class FakeWinInet:
            def InternetSetOptionW(self, a, flag, b, d):
                calls.append(flag)
                return 1

        with patch.object(wp.c, "windll", create=True) as wd:
            wd.wininet = FakeWinInet()
            wp.refresh_wininet()
        self.assertEqual(calls, [39, 37])

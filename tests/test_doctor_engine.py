import unittest
from unittest.mock import patch
from backend.anchorhop.troubleshoot import engine as e
from backend.anchorhop.troubleshoot.privacy import redact
from backend.anchorhop.troubleshoot.models import Status, Blocked


class Engine(unittest.TestCase):
    def tearDown(self):
        e._demo = False

    def test_demo(self):
        with patch.object(e.tx, "records", side_effect=AssertionError):
            r = e.run_diagnosis(True)
            self.assertEqual(len(r.items), 9)
            self.assertIn("示例", e.export_report(r))
            p = e.build_plan("codex_env")
            self.assertEqual(e.apply_plan(p).status, Status.AUTH_REQUIRED)
            self.assertFalse(p.token)
            self.assertEqual(e.apply_plan(p, True).status, Status.WARN)
            self.assertFalse(e.list_history())

    def test_single_use(self):
        p = e.build_plan("tun_network", {"action": "rebuild"})
        self.assertTrue(p.token)
        self.assertEqual(e.apply_plan(p, True).status, Status.UNVERIFIED)
        self.assertEqual(e.apply_plan(p, True).status, Status.WARN)

    def test_error(self):
        with patch.dict(e.profiles, clear=True):
            self.assertFalse(e.build_plan("unknown").token)

    def test_isolate(self):
        p = e.profiles["tun_network"]
        with (
            patch.dict(e.profiles, {"tun_network": p}, clear=True),
            patch.object(p, "diagnose", side_effect=Blocked("未确认")),
        ):
            self.assertEqual(e.run_diagnosis().items[0].status, Status.WARN)
        with (
            patch.dict(e.profiles, {"tun_network": p}, clear=True),
            patch.object(
                p,
                "diagnose",
                side_effect=RuntimeError(r"boom C:\Users\alice\secret 28.0.0.14"),
            ),
        ):
            item = e.run_diagnosis().items[0]
            self.assertEqual(item.status, Status.UNVERIFIED)
            self.assertIn("RuntimeError", item.summary)
            ev_text = " ".join(ev.value for ev in item.evidence)
            self.assertIn("RuntimeError", ev_text)
            self.assertNotIn("alice", ev_text)
            self.assertNotIn("28.0.0.14", ev_text)

    def test_mask(self):
        for value in [
            "https://sample:demo@host.invalid/data",
            "Token=demo",
            "C:/Users/demo/test",
            "123456789101",
        ]:
            self.assertNotIn("demo", redact(value))
            self.assertNotIn("123456", redact(value))
        from backend.anchorhop.troubleshoot.models import (
            DiagnosisItem,
            DiagnosisReport,
            Evidence,
        )

        rep = DiagnosisReport(
            [
                DiagnosisItem(
                    "tun_network",
                    "纯 TUN 网络",
                    Status.OK,
                    "正常",
                    [Evidence("覆盖", "28.0.0.0/8 · 198.18.0.1/16 · 192.168.31.1 · 203.0.113.7")],
                )
            ]
        )
        out = e.export_report(rep)
        self.assertIn("28.0.0.0/8", out)
        self.assertIn("198.18.0.1/16", out)
        self.assertNotIn("192.168.31.1", out)
        self.assertNotIn("203.0.113.7", out)

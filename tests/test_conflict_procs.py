import unittest
from types import SimpleNamespace as Bag
from unittest.mock import patch

from backend.anchorhop.troubleshoot import elevated
from backend.anchorhop.troubleshoot.models import Blocked, Status
from backend.anchorhop.troubleshoot.profiles import conflict_procs as cp


def fake_proc(pid, ppid, name, ct, exe=""):
    p = Bag(
        info=dict(pid=pid, ppid=ppid, name=name, create_time=ct),
        exe=lambda: exe,
    )
    return p


class ConflictProcs(unittest.TestCase):
    def test_discover_tags_and_whitelist(self):
        procs = [
            fake_proc(10, 1, "FlClash.exe", 100.0, r"D:\Apps\FlClash\FlClash.exe"),
            fake_proc(11, 10, "FlClashCore.exe", 101.0, r"D:\Apps\FlClash\FlClashCore.exe"),
            fake_proc(12, 10, "mihomo.exe", 102.0, r"D:\Apps\FlClash\mihomo.exe"),  # inside active FlClash dir -> excluded!
            fake_proc(20, 4, "svchost.exe", 50.0, r"C:\Windows\System32\svchost.exe"),
            fake_proc(21, 4, "AnchorHop.exe", 105.0, r"D:\AnchorHop\AnchorHop.exe"),
            # Orphan helper: clash-verge.exe NOT running, parent 999 gone
            fake_proc(30, 999, "verge-mihomo.exe", 200.0, r"D:\Verge\verge-mihomo.exe"),
            # Coexisting GUI + helper: uu.exe running alongside uuwintun.exe
            fake_proc(40, 20, "uu.exe", 300.0, r"D:\UU\uu.exe"),
            fake_proc(41, 40, "uuwintun.exe", 301.0, r"D:\UU\uuwintun.exe"),
        ]
        svcs = (
            {
                "clash_verge_service": dict(
                    name="clash_verge_service",
                    pid=500,
                    binpath=r"D:\Verge\svc.exe",
                    start_type="automatic",
                )
            },
            {500: "clash_verge_service"},
            {
                "clash_verge_service": dict(
                    name="clash_verge_service",
                    pid=500,
                    binpath=r"D:\Verge\svc.exe",
                    start_type="automatic",
                )
            },
        )
        with (
            patch.object(cp.psutil, "process_iter", return_value=procs),
            patch.object(cp, "_active_flclash_dirs", return_value={r"d:\apps\flclash"}),
            patch.object(cp, "_listening_by_pid", return_value={30: {7897}}),
            patch.object(cp, "_active_virtual_nics", return_value=["UU"]),
            patch.object(cp, "_service_pids", return_value=svcs),
        ):
            found = cp.discover()
            names = [x["name"] for x in found]
            self.assertNotIn("FlClash.exe", names)
            self.assertNotIn("FlClashCore.exe", names)
            self.assertNotIn("mihomo.exe", names)
            self.assertNotIn("svchost.exe", names)
            self.assertNotIn("AnchorHop.exe", names)

            by_name = {x["name"]: x for x in found}
            self.assertEqual(by_name["verge-mihomo.exe"]["tag"], "孤儿残留（主程序已退）")
            self.assertIn("7897", by_name["verge-mihomo.exe"]["evidence"])
            self.assertEqual(by_name["uu.exe"]["tag"], "共存运行中")
            self.assertEqual(by_name["uuwintun.exe"]["tag"], "共存运行中")
            self.assertEqual(by_name["clash_verge_service"]["tag"], "后台服务（需 UAC 临时停止）")
            self.assertTrue(by_name["clash_verge_service"]["requires_admin"])

    def test_empty_selection_refused(self):
        with self.assertRaises(Blocked):
            cp.plan({"selected": []})

    def test_pid_reuse_and_graceful_vs_force(self):
        target = dict(
            pid=4321,
            create_time=500.0,
            exe=r"D:\Verge\verge-mihomo.exe",
            name="verge-mihomo.exe",
        )
        # 1. PID reused (create_time mismatch) -> skipped safely
        mock_p = Bag(
            create_time=lambda: 999.0,
            name=lambda: "verge-mihomo.exe",
            exe=lambda: r"D:\Verge\verge-mihomo.exe",
            is_running=lambda: True,
        )
        with patch.object(cp.psutil, "Process", return_value=mock_p):
            ok, msg = cp._stop_one_process(target, allow_force=True, wait_seconds=0.05)
            self.assertFalse(ok)
            self.assertIn("PID 复用", msg)

        # 2. Graceful timeout with allow_force=False -> does NOT terminate
        called = []
        mock_p2 = Bag(
            create_time=lambda: 500.0,
            name=lambda: "verge-mihomo.exe",
            exe=lambda: r"D:\Verge\verge-mihomo.exe",
            is_running=lambda: True,
            terminate=lambda: called.append("terminate"),
            kill=lambda: called.append("kill"),
            wait=lambda timeout=2: None,
        )
        with (
            patch.object(cp.psutil, "Process", return_value=mock_p2),
            patch.object(cp, "_close_windows"),
        ):
            ok, msg = cp._stop_one_process(target, allow_force=False, wait_seconds=0.02)
            self.assertFalse(ok)
            self.assertEqual(called, [])

            ok2, msg2 = cp._stop_one_process(target, allow_force=True, wait_seconds=0.02)
            self.assertTrue(ok2)
            self.assertEqual(called, ["terminate"])

    def test_stop_service_whitelist_guard(self):
        for forbidden in ("FlClashHelperService", "WinDefend", "EventLog", "evil; calc"):
            with self.assertRaises(Blocked):
                elevated.stop_service(forbidden)

    def test_diagnose_clean(self):
        with (
            patch.object(cp, "discover", return_value=[]),
            patch.object(cp, "discover_autostart", return_value=([], [])),
        ):
            item = cp.diagnose()
            self.assertEqual(item.status, Status.OK)
            self.assertEqual(item.actions, [])

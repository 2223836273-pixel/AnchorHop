import unittest, tempfile, stat
from pathlib import Path
from unittest.mock import patch
from backend.anchorhop.troubleshoot import transaction as t


class Transaction(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name).resolve()
        self.p = d / "a"
        self.p.write_bytes(b"first")
        for p in [
            patch.object(t, "ROOT", d / "backup"),
            patch.object(t, "seal", lambda b: b[::-1]),
            patch.object(t, "unseal", lambda b: b[::-1]),
        ]:
            p.start()
            self.addCleanup(p.stop)

    def edit(self, locked=False):
        return t.Edit(self.p, b"first", b"second", locked)

    def test_codex_roundtrip(self):
        from backend.anchorhop.troubleshoot import engine as e
        from backend.anchorhop.troubleshoot.profiles import codex_env as m

        raw = b"HTTPS_PROXY=http://localhost:11111\r\n"
        self.p.write_bytes(raw)
        with (
            patch.object(m, "discover", return_value=self.p),
            patch.object(m, "unused", return_value=True),
            patch.object(m.ls, "candidates", return_value=[dict(port=11112)]),
            patch.object(m.ls, "handshake", return_value=True),
            patch.object(m.ls, "tcp", return_value=True),
            patch.object(m.ls, "probe", return_value=(True, "HTTP 401")),
        ):
            plan = e.build_plan("codex_env")
            result = e.apply_plan(plan, confirm=True)
            self.assertEqual(result.status, "ok")
            self.assertEqual(len(result.evidence), 3)
            self.assertIn(b"11112", self.p.read_bytes())
            self.assertEqual(e.rollback_entry(result.entry_id).status, "ok")
            self.assertEqual(self.p.read_bytes(), raw)

    def test_gemini_roundtrip(self):
        import json
        from backend.anchorhop.troubleshoot import engine as e
        from backend.anchorhop.troubleshoot.profiles import gemini_flags as m

        p = self.p.parent / "default.json"
        old = json.dumps(
            dict(
                flags={m.KEY: False},
                rawWizPayload=json.dumps(dict(flags={m.KEY: False})),
            )
        ).encode()
        p.write_bytes(old)
        with (
            patch.object(m, "discover", return_value=p.parent),
            patch.object(m, "guard"),
            patch.object(m, "log", return_value=p.parent / "missing"),
        ):
            plan = e.build_plan("gemini_flags", {"lock_readonly": True})
            result = e.apply_plan(plan, True)
            self.assertEqual(result.status, "unverified")
            self.assertTrue(t.readonly(p))
            self.assertEqual(e.rollback_entry(result.entry_id).status, "ok")
            self.assertFalse(t.readonly(p))
            self.assertEqual(p.read_bytes(), old)

    def test_managed_proxy(self):
        import json
        from backend.anchorhop.troubleshoot import engine as e
        from backend.anchorhop.troubleshoot.profiles import windows_store as m
        from backend.anchorhop import control

        path = self.p.parent / "shared_preferences.json"
        settings = dict(
            networkProps=dict(systemProxy=True),
            vpnProps=dict(systemProxy=True),
            patchClashConfig={"mixed-port": 12345},
        )
        before = json.dumps(
            {"flutter.config": json.dumps(settings), "sentinel": 42}
        ).encode()
        path.write_bytes(before)
        windows = dict(server="localhost:12345", enabled=True, pac="")
        snapshot = dict(tun=True, network=True, port=12345, settings=windows.copy())
        read = control.read_pref

        def update(effect, restore=False):
            windows["enabled"] = restore

        with (
            patch.object(m, "discover", return_value=snapshot),
            patch.object(
                m.ls,
                "candidates",
                return_value=[dict(port=12345, process="flclashcore.exe")],
            ),
            patch.object(control, "is_open", return_value=False),
            patch.object(control, "read_pref", side_effect=lambda: read(path.parent)),
            patch.object(m.wp, "settings", return_value=windows),
            patch.object(m.wp, "change", side_effect=update),
        ):
            plan = e.build_plan("windows_store", dict(action="disable_proxy"))
            self.assertEqual(len(plan.diffs), 3)
            result = e.apply_plan(plan, True)
            self.assertEqual(result.status, "unverified")
            self.assertFalse(windows["enabled"])
            self.assertFalse(read(path.parent)[3]["networkProps"]["systemProxy"])
            self.assertEqual(e.rollback_entry(result.entry_id).status, "ok")
            self.assertTrue(windows["enabled"])
            self.assertEqual(path.read_bytes(), before)

    def test_store_roundtrip(self):
        from backend.anchorhop.troubleshoot import engine as e
        from backend.anchorhop.troubleshoot.profiles import windows_store as m

        state = [False]
        with (
            patch.object(m, "discover", return_value=dict(exempt=False)),
            patch.object(m.wp, "exempt", side_effect=lambda: state[0]),
            patch.object(
                m.elevated,
                "store",
                side_effect=lambda remove=False: state.__setitem__(0, not remove),
            ),
        ):
            result = e.apply_plan(
                e.build_plan("windows_store", dict(action="exempt")), True
            )
            self.assertTrue(state[0])
            self.assertEqual(e.rollback_entry(result.entry_id).status, "ok")
            self.assertFalse(state[0])

    def test_restore(self):
        k = t.commit("a", "test", [self.edit(True)])
        self.assertTrue(t.readonly(self.p))
        self.assertEqual(t.history()[0].entry_id, k)
        t.rollback(k, None)
        self.assertFalse(t.readonly(self.p))
        self.assertEqual(self.p.read_bytes(), b"first")

    def test_keep_lock(self):
        self.p.chmod(stat.S_IREAD)
        k = t.commit("a", "test", [self.edit()])
        t.rollback(k, None)
        self.assertTrue(t.readonly(self.p))
        self.p.chmod(stat.S_IWRITE)

    def test_preflight(self):
        e = self.edit()
        self.p.write_bytes(b"other")
        with self.assertRaises(t.Blocked):
            t.commit("x", "x", [e])
        self.assertEqual(self.p.read_bytes(), b"other")

    def test_conflict(self):
        k = t.commit("a", "test", [self.edit()])
        self.p.write_bytes(b"other")
        with self.assertRaises(t.Blocked):
            t.rollback(k, None)
        self.assertEqual(self.p.read_bytes(), b"other")

    def test_backup(self):
        with patch.object(t, "atomic", side_effect=OSError), self.assertRaises(OSError):
            t.commit("x", "x", [self.edit()])
        self.assertEqual(self.p.read_bytes(), b"first")

    def test_late_failure(self):
        with self.assertRaises(OSError):
            t.commit(
                "x",
                "x",
                [self.edit()],
                effect={"kind": "test"},
                execute=lambda e: (_ for _ in ()).throw(OSError()),
            )
        self.assertEqual(self.p.read_bytes(), b"first")
        self.assertEqual(t.history()[0].state, "restored")

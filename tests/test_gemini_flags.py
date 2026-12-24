import unittest, tempfile, json
from pathlib import Path
from unittest.mock import patch
from backend.anchorhop.troubleshoot.profiles import gemini_flags as g


class Gemini(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        self.p = self.root / "default.json"
        self.obj = {
            "flags": {g.KEY: False, "other": False},
            "rawWizPayload": json.dumps({"flags": {g.KEY: False}}),
            "extra": 42,
        }
        self.p.write_text(json.dumps(self.obj))

    def test_both(self):
        (self.root / "active_account.json").write_text('{"accountId":"42"}')
        (self.root / "42.json").write_bytes(self.p.read_bytes())
        (self.root / "43.json").write_bytes(b"invalid")
        edits, diff = g.changes(self.root, True)
        self.assertEqual((len(edits), len(diff)), (2, 4))
        for e in edits:
            self.assertTrue(e.freeze)
            data = json.loads(e.after)
            self.assertTrue(data["flags"][g.KEY])
            self.assertTrue(json.loads(data["rawWizPayload"])["flags"][g.KEY])
            self.assertFalse(data["flags"]["other"])
            self.assertEqual(data["extra"], 42)
            e.path.write_bytes(e.after)
        self.assertEqual(g.changes(self.root), ([], []))

    def test_bad(self):
        for v in ["false", 0, None]:
            self.obj["flags"][g.KEY] = v
            self.p.write_text(json.dumps(self.obj))
            with self.assertRaises(g.Blocked):
                g.changes(self.root)

    def test_invalid_inner(self):
        self.obj["rawWizPayload"] = "{}"
        self.p.write_text(json.dumps(self.obj))
        with self.assertRaises(g.Blocked):
            g.changes(self.root)

    def test_log(self):
        with patch.object(g, "log", return_value=self.root / "fake.log"):
            self.assertEqual(g.verify().status, g.Status.UNVERIFIED)
            g.log().write_bytes(b"Enabling proxy resolver")
            self.assertEqual(g.verify().status, g.Status.OK)
            self.assertEqual(
                g.verify(g.log().stat().st_size).status, g.Status.UNVERIFIED
            )

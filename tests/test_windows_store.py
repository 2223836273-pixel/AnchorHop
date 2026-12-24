import unittest
from unittest.mock import patch
from backend.anchorhop.troubleshoot.profiles import windows_store as w


class Store(unittest.TestCase):
    def test_vpn_only(self):
        d = dict(
            network=False,
            vpn=True,
            port=12342,
            tun=True,
            settings=dict(enabled=True, server="localhost:12342", pac=""),
        )
        settings = {
            "networkProps": {"systemProxy": False},
            "vpnProps": {"systemProxy": True},
        }

        def preferences(change):
            change(settings, {"mixed-port": 12342})

        with (
            patch.object(w, "discover", return_value=d),
            patch.object(w.tun, "preferences", side_effect=preferences),
            patch.object(
                w.ls,
                "candidates",
                return_value=[dict(port=12342, process="flclashcore.exe")],
            ) as candidates,
        ):
            self.assertTrue(w.owned(d))
            op = w.plan({"action": "disable_proxy"})
            self.assertIn("vpnProps", op.diffs[0].old)
            self.assertFalse(any(x["systemProxy"] for x in settings.values()))
            for overrides in (
                dict(enabled=False),
                dict(pac="set"),
                dict(server="localhost:12343"),
            ):
                self.assertFalse(
                    w.owned(dict(d, settings={**d["settings"], **overrides}))
                )
            self.assertFalse(w.owned(dict(d, vpn=False)))
            candidates.return_value = [dict(port=12342, process="other.exe")]
            self.assertFalse(w.owned(d))

    def test_missing(self):
        with patch.object(w, "installed", return_value=False):
            self.assertEqual(w.diagnose().status, "na")

    def test_preexisting(self):
        with (
            patch.object(w, "discover", return_value={"exempt": True}),
            self.assertRaises(w.Blocked),
        ):
            w.plan({"action": "exempt"})

    def test_owned(self):
        data = dict(
            network=True,
            port=12345,
            settings=dict(server="localhost:12345", enabled=True, pac=""),
        )
        with patch.object(
            w.ls,
            "candidates",
            return_value=[dict(port=12345, process="flclashcore.exe")],
        ):
            self.assertTrue(w.owned(data))
            data["settings"]["pac"] = "test"
            self.assertFalse(w.owned(data))

    def test_exempt(self):
        with patch.object(w.wp, "query", return_value="abc " + w.wp.PFN.upper() + " "):
            self.assertTrue(w.wp.exempt())
        with patch.object(w.wp, "query", return_value=w.wp.PFN + "x"):
            self.assertFalse(w.wp.exempt())

    def test_confirm(self):
        with self.assertRaises(w.Blocked):
            w.plan({})

import sys
import unittest
from unittest.mock import patch

from backend.anchorhop import net
from frontend_qt.timing import timed_health


class DesktopChecks(unittest.TestCase):
    def test_stage_timing(self):
        def ready():
            return 1080, {"mode": "rule"}

        def environment(*args):
            return "示例"

        def state():
            return ("relay", "example", "exit", "rule", (), 1080)

        def api(op, *args):
            return {"delay": 15}

        def probe(port, url, ip=False):
            if not ip:
                return "200"
            return "" if "api6" in url else "192.0.2.1"

        previous = sys.getprofile()
        with (
            patch("backend.anchorhop.live.metadata", return_value={}),
            patch.multiple(
                net,
                ready=ready,
                environment=environment,
                state=state,
                api=api,
                probe=probe,
            ),
        ):
            (lines, ok, _), durations = timed_health("192.0.2.1", "https://example.org")
            self.assertTrue(ok)
            self.assertEqual(len(lines), 6)
            self.assertEqual(len(durations), 6)
            self.assertTrue(all(t.endswith(" ms") for t in durations))
        self.assertIs(sys.getprofile(), previous)

    def test_no_controller(self):
        def ready():
            raise ValueError

        with patch.object(net, "ready", ready), patch.object(net, "probe") as probe:
            (_, ok, _), durations = timed_health("", "")
            self.assertFalse(ok)
            self.assertEqual(durations[3:], ["—"] * 3)
            probe.assert_not_called()

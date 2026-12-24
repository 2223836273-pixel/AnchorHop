import unittest
from unittest.mock import patch
from backend.anchorhop.troubleshoot.profiles import codex_env as m


class Codex(unittest.TestCase):
    def test_windows_short_reads(self):
        with patch.object(m.socket, "create_connection") as connect:
            sock = connect.return_value.__enter__.return_value
            for chunks, ok in [
                ([b"\x05", b"\x00"], True),
                ([b"\x05", b""], False),
                ([b"\x05\xff"], False),
                ([TimeoutError()], False),
            ]:
                sock.recv.reset_mock()
                sock.recv.side_effect = chunks
                self.assertEqual(m.ls.handshake(12342), ok)
                self.assertEqual(sock.recv.call_args_list[0].args, (2,))

    def test_denied_process_name(self):
        from types import SimpleNamespace as Bag
        from backend.anchorhop import core

        ls = m.ls
        row = Bag(
            status=ls.psutil.CONN_LISTEN, laddr=Bag(ip=ls.HOST, port=12342), pid=42
        )
        with (
            patch.object(ls, "config", return_value={}),
            patch.object(ls.control, "options", return_value={}),
            patch.object(ls.win_proxy, "settings", return_value=dict(enabled=False)),
            patch.object(ls.psutil, "net_connections", return_value=[row]),
            patch.object(ls.psutil, "Process", side_effect=ls.psutil.AccessDenied()),
            patch.object(core, "port_app", return_value="FlClashCore.exe") as owner,
            patch.object(ls, "handshake", return_value=True) as hello,
        ):
            self.assertEqual(ls.candidates()[0]["port"], 12342)
            owner.assert_called_once_with(12342)
            owner.return_value = "unverified.exe"
            self.assertFalse(ls.candidates())
            hello.assert_called_once_with(12342)

    def test_rewrite(self):
        raw = b'\xef\xbb\xbfHTTP_PROXY="http://example:demo@127.0.0.1:12340" # note\r\nhttps_proxy=http://localhost:12340\nAll_Proxy=socks5h://localhost:12340'
        with patch.object(m, "unused", return_value=True):
            new, diff, _ = m.rewrite(raw, 12341)
            self.assertEqual(new, raw.replace(b"12340", b"12341"))
            self.assertEqual(len(diff), 3)
            self.assertNotIn("demo", str(diff))

    def test_keep(self):
        raw = b"NO_PROXY=http://localhost:12340\nHTTP_PROXY=http://test.invalid:12340\nall_proxy=http://localhost:12340"
        with patch.object(m, "unused", return_value=False) as f:
            self.assertEqual(m.rewrite(raw, 12342)[0], raw)
            f.assert_called_once()

    def test_probe(self):
        for code in [401, 403, 407]:
            with patch.object(m.ls.http.client, "HTTPSConnection") as conn:
                conn.return_value.getresponse.return_value.status = code
                self.assertEqual(m.ls.probe(12341)[0], code != 407)

    def test_listeners(self):
        from types import SimpleNamespace as Bag

        ls = m.ls
        row = Bag(
            status=ls.psutil.CONN_LISTEN, laddr=Bag(ip=ls.HOST, port=12342), pid=123
        )
        with (
            patch.object(ls, "config", return_value={"mixed-port": 12342}),
            patch.object(ls.control, "options", return_value={"mixed-port": 12342}),
            patch.object(
                ls.win_proxy,
                "settings",
                return_value=dict(enabled=True, server="localhost:12342"),
            ),
            patch.object(ls.psutil, "net_connections", return_value=[row]),
            patch.object(ls.psutil, "Process") as proc,
            patch.object(ls, "handshake", return_value=True),
        ):
            proc.return_value.name.return_value = "unknown.exe"
            self.assertEqual(ls.candidates(), [])
            proc.return_value.name.return_value = "mihomo.exe"
            self.assertEqual(len(ls.candidates()[0]["sources"]), 3)

    def test_multiple(self):
        with (
            patch.object(m.ls, "candidates", return_value=[{"port": 1}, {"port": 2}]),
            self.assertRaises(m.Blocked),
        ):
            m.plan({})

    def test_restart_guard(self):
        with self.assertRaises(m.Blocked):
            m.restart()

import unittest
from backend.anchorhop.troubleshoot.win_routes import Route, gaps, Row, Table, c


class Routes(unittest.TestCase):
    def test_mock_api(self):
        from unittest.mock import patch
        from backend.anchorhop.troubleshoot import win_routes as w

        table = Table()
        table.count = 1
        table.row.index = 9
        table.row.length = 8
        table.row.destination.addr[0] = 28

        def fake(family, ptr):
            c.cast(ptr, c.POINTER(c.POINTER(Table)))[0] = c.pointer(table)
            return 0

        with patch.object(c, "WinDLL") as dll:
            dll.return_value.GetIpForwardTable2.side_effect = fake
            self.assertEqual(w.routes(9)[0].prefix, "28.0.0.0/8")
            dll.return_value.FreeMibTable.assert_called_once()

    def test_layout(self):
        self.assertEqual(
            (c.sizeof(Row), Row.next.offset, Row.metric.offset, Table.row.offset),
            (104, 44, 84, 8),
        )

    def test_parent(self):
        self.assertFalse(gaps("28.0.0.0/8", [Route("16.0.0.0/4", 1)], 1))

    def test_split(self):
        self.assertFalse(
            gaps(
                "198.18.0.0/15",
                [Route("198.18.0.0/16", 2), Route("198.19.0.0/16", 2)],
                2,
            )
        )

    def test_override(self):
        self.assertEqual(
            gaps("28.0.0.0/8", [Route("0.0.0.0/0", 2), Route("28.1.0.0/16", 3)], 2),
            ["28.1.0.0/16"],
        )

    def test_missing(self):
        self.assertEqual(gaps("28.0.0.0/8", [Route("0.0.0.0/0", 1)], 2), ["28.0.0.0/8"])

    def test_tie(self):
        rows = [Route("0.0.0.0/0", i) for i in [1, 2]]
        self.assertFalse(gaps("28.0.0.0/8", rows, 2, lambda x: rows[1]))

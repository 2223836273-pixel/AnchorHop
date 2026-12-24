"""IPv4 IP Helper bindings. Only the documented prefix of MIB_IF_ROW2 is needed."""

import ctypes as c
import socket
from ipaddress import IPv4Address, IPv4Network, summarize_address_range
from dataclasses import dataclass

U = c.c_uint32
B = c.c_ubyte
Q = c.c_uint64


class Address(c.Structure):
    _fields_ = [
        ("family", c.c_ushort),
        ("port", c.c_ushort),
        ("addr", B * 4),
        ("rest", U * 5),
    ]


class Row(c.Structure):
    _fields_ = [
        ("luid", Q),
        ("index", U),
        ("destination", Address),
        ("length", B),
        ("next", Address),
        ("site", B),
        ("valid", U),
        ("preferred", U),
        ("metric", U),
        ("protocol", U),
        ("flags", B * 4),
        ("age", U),
        ("origin", U),
    ]


class Table(c.Structure):
    _fields_ = [("count", U), ("row", Row)]


class Interface(c.Structure):
    _fields_ = [
        ("luid", Q),
        ("index", U),
        ("guid", B * 16),
        ("alias", c.c_wchar * 257),
        ("description", c.c_wchar * 257),
        ("remaining", B * 2048),
    ]


@dataclass(frozen=True)
class Route:
    prefix: str
    index: int
    hop: str = ""
    luid: int = 0
    metric: int = 0


def route(r):
    return Route(
        str(
            IPv4Network((socket.inet_ntoa(bytes(r.destination.addr)), r.length), False)
        ),
        r.index,
        socket.inet_ntoa(bytes(r.next.addr)),
        r.luid,
        r.metric,
    )


def routes(index=None):
    api = c.WinDLL("iphlpapi")
    t = c.POINTER(Table)()
    if api.GetIpForwardTable2(socket.AF_INET, c.byref(t)):
        raise OSError()
    try:
        rows = (Row * t.contents.count).from_address(
            c.addressof(t.contents) + Table.row.offset
        )
        return [route(r) for r in rows if index is None or index == r.index]
    finally:
        api.FreeMibTable(t)


def best(ip):
    dst = Address()
    dst.family = socket.AF_INET
    dst.addr[:] = IPv4Address(ip).packed
    row = Row()
    src = Address()
    if c.WinDLL("iphlpapi").GetBestRoute2(
        None, 0, None, c.byref(dst), 0, c.byref(row), c.byref(src)
    ):
        raise OSError()
    return route(row)


def interface(index):
    r = Interface()
    r.index = index
    if c.WinDLL("iphlpapi").GetIfEntry2(c.byref(r)):
        raise OSError()
    return r.alias, r.luid


def gaps(pool, table, index, lookup=None):
    """Partition at every prefix boundary. Ask Windows to resolve competing interfaces."""
    pool = IPv4Network(pool, False)
    a = int(pool.network_address)
    b = int(pool.broadcast_address) + 1
    points = {a, b}
    entries = []
    for r in table:
        n = IPv4Network(r.prefix, False)
        if n.overlaps(pool):
            points.update(
                (max(a, int(n.network_address)), min(b, int(n.broadcast_address) + 1))
            )
            entries.append((n, r))
    points = sorted(points)
    out = []
    for lo, end in zip(points, points[1:]):
        ip = IPv4Address(lo)
        matches = [(n.prefixlen, r) for n, r in entries if ip in n]
        depth = max((d for d, _ in matches), default=-1)
        winners = [r for d, r in matches if d == depth]
        if len({r.index for r in winners}) > 1 and lookup:
            ok = lookup(str(ip)).index == index
        else:
            ok = bool(winners) and {r.index for r in winners} == {index}
        if not ok:
            out.extend(map(str, summarize_address_range(ip, IPv4Address(end - 1))))
    return out

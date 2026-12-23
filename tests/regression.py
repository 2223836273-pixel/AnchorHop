import os
import tempfile
from pathlib import Path

sandbox = tempfile.TemporaryDirectory(prefix="AnchorHop35-qa-")
base = Path(sandbox.name).resolve()
os.environ.update(APPDATA=str(base), LOCALAPPDATA=str(base))
if not __debug__:
    raise RuntimeError("assertions required")
import json
import threading
from unittest.mock import patch

import yaml

from backend.anchorhop import control as ctrl
from backend.anchorhop import dashboard as dash
from backend.anchorhop import live, net
from backend.anchorhop import repair as rr
from backend.anchorhop.live import SETS, WAYS, attach, check_rows, linked, payload, sync
from backend.anchorhop.rules import FIVE, STATIC_NAME, build
from backend.anchorhop.transfer import merge, seal, smart, unseal


def rejects(fn, *args):
    try:
        fn(*args)
    except Exception:
        return
    raise AssertionError("expected rejection")


account = [
    "https://example.invalid/demo-sub-333",
    "192.0.2.3",
    "9000",
    "demo-user",
    "pw-abc-7",
]
for text, protocol in [
    ("IP：192.0.2.3\n端口:9000\n账号:demo-user\n密码:pw-abc-7", "socks5"),
    ("http://demo-user:pw-abc-7@192.0.2.3:9000", "http"),
    ("socks5://demo-user:pw-abc-7@192.0.2.3:9000", "socks5"),
    (":".join(account[1:]), "socks5"),
]:
    a, b = smart(text)
    assert a == protocol and list(b) == account[1:]
for host, user, pwd, proto, value, want in [
    ("Host", "User", "Pass", "Protocol", "SOCKS5 代理", "socks5"),
    ("Server", "Username", "Password", "Type", "HTTP proxy", "http"),
    ("IPv4", "USER", "PASS", "TYPE", " SOCKS 5 ", "socks5"),
]:
    raw = f"{host} : 192.0.2.3\nPort: 9000\n{user}=demo-user\n{pwd}： pw-abc-7\n{proto}: {value}"
    assert smart(raw) == (want, tuple(account[1:]))
rejects(smart, raw.replace(value, "HTTPS"))
print("English labels OK")
rows = []
for i, w in enumerate(WAYS):
    rows.extend(
        [
            ["PAIR", f"a{i}.exe|www.test.net", w],
            ["DOMAIN", f"b{i}.test.net", w],
            ["DOMAIN-SUFFIX", f"site{i}.net", w],
            ["PROCESS-NAME", f"app{i}.exe", w],
        ]
    )
check_rows(rows)
assert len(live.OLD_SETS) == 12 and len(SETS) == 16
for n, k, w in SETS:
    data = payload(rows, k, w)
    assert len(data) == 1 and "empty-set" not in data[0] and "NOT" not in data[0]
for idx in range(3):
    conf = yaml.safe_load(build(account, None, "http", idx, "demo|广告", "manual")[0])
    assert conf["proxies"][0]["type"] == "http"
    assert conf["proxy-groups"][-1]["type"] == ("url-test" if idx == 1 else "fallback")
    assert conf["rules"] == FIVE
    obj = yaml.safe_load(attach(conf, rows))
    assert (
        linked(obj) and obj["rules"][:2] == FIVE[:2] and obj["rules"][14:] == FIVE[2:]
    )
    path = base / f"test{idx}.yaml"
    path.write_text(yaml.safe_dump(obj, allow_unicode=True), "utf8")
p = live.HOME / "profiles/11.yaml"
p.parent.mkdir(parents=True)
p.write_bytes(path.read_bytes())
assert sync([], (p, "rule"))
root = p.parent / "providers/11/rules"


def view():
    return {x.name: x.read_bytes() for x in root.iterdir()}


initial = view()
original = live.atomic
calls = []


def fail(f, b):
    calls.append(f)
    if len(calls) == 7:
        raise OSError()
    original(f, b)


with patch.object(live, "atomic", fail):
    rejects(sync, rows, (p, "rule"))
assert view() == initial and len(initial) == 13
assert sync(rows, (p, "rule")) and view() != initial
print("rules, rollback OK")
d = dict(
    account=account,
    rules=rows,
    sites=["https://example.org", ""],
    options=["socks5", 0, "a|b", ""],
    aliases={"a.exe": "alias"},
    preset=0,
)
blob = seal(d, "demo-password")
assert unseal(blob, "demo-password") == d
rejects(unseal, blob, "bad-password")
rejects(unseal, blob[:-1] + bytes([blob[-1] ^ 1]), "demo-password")
rejects(merge, rows, [["DOMAIN", "b0.test.net", "STATIC"]])
assert merge(rows, rows) == rows
print("transfer OK")


class Fake:
    target = "A"
    mode = "global"
    race = False

    def __init__(self, *a, **kw):
        pass

    def connect(self):
        pass

    def close(self):
        pass

    def request(self, method, path, body, headers):
        assert headers["Authorization"] == "Bearer mock-secret-356"
        self.status = 200
        g = dict(now=Fake.target, all=["A", "B", net.AUTO])
        if method == "PUT":
            assert path.startswith("/proxies/")
            Fake.target = "A" if Fake.race else json.loads(body)["name"]
            self.status = 204
        elif method == "PATCH":
            assert json.loads(body) == {"mode": "rule"}
            Fake.mode = "rule"
            self.status = 204
        elif path == "/configs":
            self.data = {"mixed-port": 20000, "mode": Fake.mode}
        elif path == "/proxies":
            self.data = {
                "proxies": {net.GROUP: g, STATIC_NAME: {}, net.AUTO: {"now": "A"}}
            }
        elif "/delay?" in path:
            self.data = {"delay": 50}
        else:
            self.data = g

    def getresponse(self):
        return self

    def read(self, size):
        return json.dumps(self.data).encode()


with (
    patch.object(ctrl, "control_info", return_value=(23456, "mock-secret-356")),
    patch.object(ctrl, "port_app", return_value="FlClashCore.exe"),
    patch.object(ctrl.http.client, "HTTPConnection", Fake),
):
    old = net.state()
    assert net.switch(old, None)[3] == "rule"
    rejects(net.switch, old, "B")
    assert net.switch(net.state(), "B")[0] == "B"
    assert net.switch(net.state(), net.AUTO)[1] == "A"
    Fake.race = True
    rejects(net.switch, net.state(), "B")
    assert net.api("batch", net.GROUP)["delay"] == 50
    rejects(net.api, "select", "other", "A")
    with (
        patch.object(net, "ready", return_value=(20000, {"mode": "rule"})),
        patch.object(net, "probe", side_effect=["192.0.2.3", "", "200"]),
        patch.dict(os.environ, {"HTTPS_PROXY": "http://user:forbidden@127.0.0.1:9999"}),
    ):
        lines, ok, sample = net.health(account[1], "https://example.org")
        assert (
            sample == net.state()
            and ok
            and len(lines) == 6
            and "forbidden" not in str(lines)
            and "端口冲突" in lines[2]
        )
    with (
        patch.object(net, "ready", return_value=(20000, {"mode": "rule"})),
        patch.object(net, "probe", side_effect=["192.0.2.4", "::1", "403"]),
    ):
        assert not net.health(account[1], "https://example.org")[1]
with (
    patch.object(net, "ready", return_value=(20000, {})),
    patch.object(net, "state", side_effect=OSError),
    patch.object(net, "probe") as probe35,
):
    assert net.health("", "")[1:] == (False, None)
    probe35.assert_not_called()
for now in ("", "REJECT", "DIRECT", "A"):
    table = {net.AUTO: {"all": ["A"], "now": now}}
    with (
        patch.object(net, "read_api", return_value={"proxies": table}),
        patch.object(net, "api", return_value={"delay": 20}) as delay,
    ):
        net.measure(net.AUTO)
        if now == "A":
            delay.assert_called_once_with("delay", "A")
        else:
            delay.assert_called_once_with("batch", net.AUTO)
assert not net.resolve_node({"A": {"now": "B"}, "B": {"now": "A"}}, "A")
print("controller + diagnosis OK")
assert not rr.auto_enabled()
r = dict(id="1", start="t", metadata={"process": "a0.exe", "host": "www.test.net"})
assert rr.effective(rows, r) == "DIRECT" and rr.fingerprint(r) != rr.fingerprint(
    dict(r, start="x")
)
assert [dash.route([x]) for x in ("DIRECT", STATIC_NAME, "订阅中转")] == ["D", "J", "R"]
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote


class Local(BaseHTTPRequestHandler):
    node = "节点 A"
    mode = "global"

    def log_message(self, *a):
        pass

    def answer(self, value=None):
        assert self.headers["Authorization"] == "Bearer TEST_ONLY"
        self.send_response(Local.empty if value is None else 200)
        self.end_headers()
        if value is not None:
            self.wfile.write(json.dumps(value).encode())

    def do_GET(self):
        g = {"all": ["节点 A", "节点 B", net.AUTO], "now": Local.node}
        if self.path == "/configs":
            self.answer({"mixed-port": 17890, "mode": Local.mode})
        elif self.path == "/proxies":
            self.answer(
                {
                    "proxies": {
                        net.GROUP: g,
                        STATIC_NAME: {},
                        net.AUTO: {"now": "节点 A"},
                    }
                }
            )
        elif unquote(self.path) == "/proxies/订阅中转":
            self.answer(g)
        elif unquote(self.path).startswith("/group/订阅中转/delay?timeout=6000"):
            self.answer({"节点 A": 12})
        elif unquote(self.path).startswith("/proxies/节点 A/delay?timeout=6000"):
            self.answer({"delay": 12})
        else:
            self.send_error(404)

    def body(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def do_PATCH(self):
        assert self.path == "/configs" and self.body() == {"mode": "rule"}
        Local.mode = "rule"
        self.answer()

    def do_PUT(self):
        assert unquote(self.path) == "/proxies/订阅中转"
        Local.node = self.body()["name"]
        self.answer()


with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with (
            patch.object(
                ctrl, "control_info", return_value=(server.server_port, "TEST_ONLY")
            ),
            patch.object(ctrl, "port_app", return_value="FlClashCore.exe"),
        ):
            for Local.empty in (204, 200):
                Local.mode = "global"
                Local.node = "节点 A"
                assert net.switch(net.state(), None)[3] == "rule"
                assert net.switch(net.state(), "节点 B")[0] == "节点 B"
            assert net.switch(net.state(), "节点 B")[0] == "节点 B"
            assert net.switch(net.state(), net.AUTO)[1] == "节点 A"
            assert net.api("delay", "节点 A")["delay"] == 12
            assert net.api("batch", net.GROUP)["节点 A"] == 12
            rejects(
                ctrl._request, "/configs", ctrl.HOME, False, "PATCH", {"mode": "global"}
            )
            rejects(ctrl._request, "/connections", ctrl.HOME, True)
    finally:
        server.shutdown()
print("loopback HTTP OK")
sandbox.cleanup()

import re, os, socket, subprocess
from pathlib import Path
from .. import listeners as ls
from ..models import (
    Blocked,
    Status,
    DiagnosisItem,
    RepairAction,
    DiffLine,
    VerifyResult,
    Evidence,
)
from ..registry import Operation
from ..transaction import Edit

ID = "codex_env"
TITLE = "Codex 应用代理"
ACTION = RepairAction("port", "修正本机代理端口")
LINE = re.compile(
    rb"""(?i)^(?:\xef\xbb\xbf)?[ \t]*(?:export\s+)?((?:HTTP|HTTPS|ALL)_PROXY)\s*=\s*(['"]?)(https?|socks5h?)://(?:[^/\s@]+@)?(localhost|127\.0\.0\.1|\[::1\]):(\d{1,5})/?\2[ \t]*(?:#.*)?$"""
)


def discover():
    home = os.environ.get("CODEX_HOME")
    return (Path(home) if home else Path.home() / ".codex") / ".env"


def unused(host, port):
    try:
        with socket.create_connection((host, port), timeout=1):
            return False
    except ConnectionRefusedError:
        return True
    except OSError:
        raise Blocked("旧端口未明确拒绝连接，暂不改写") from None


def rewrite(raw, port):
    lines = raw.splitlines(True)
    diff = []
    hosts = set()
    seen = set()
    for i, line in enumerate(lines):
        m = LINE.fullmatch(line.rstrip(b"\r\n"))
        if not m:
            continue
        key, _, scheme, addr, old = m.groups()
        if key.lower() in seen:
            raise Blocked("存在重复代理变量，请先核对")
        seen.add(key.lower())
        host = addr.decode().strip("[]")
        if host.lower() == "localhost":
            host = "localhost"
        if int(old) == port or not 0 < int(old) < 65536 or not unused(host, int(old)):
            continue
        if scheme.lower() == b"https" or host == "::1":
            raise Blocked("需人工核对 TLS 代理或 IPv6 监听")
        value = key.decode() + "=" + scheme.decode() + "://本机:"
        diff.append(DiffLine(".env", i + 1, value + old.decode(), value + str(port)))
        lines[i] = line[: m.start(5)] + str(port).encode() + line[m.end(5) :]
        hosts.add(host)
    return b"".join(lines), diff, hosts


def diagnose():
    p = discover()
    if not p.is_file():
        return DiagnosisItem(ID, TITLE, Status.NA, "未发现应用配置")
    choices = ls.candidates()
    if not choices:
        return DiagnosisItem(ID, TITLE, Status.UNVERIFIED, "未确认代理监听归属")
    if len(choices) > 1:
        return DiagnosisItem(
            ID,
            TITLE,
            Status.WARN,
            "多个候选，请选择代理",
            actions=[ACTION],
            candidates=choices,
        )
    _, diff, _ = rewrite(p.read_bytes(), choices[0]["port"])
    return DiagnosisItem(
        ID,
        TITLE,
        Status.ERROR if diff else Status.OK,
        f"发现 {len(diff)} 行明确拒绝连接的错误端口",
        actions=[ACTION] if diff else [],
        candidates=choices,
    )


def verify(port):
    tcp = ls.tcp(port)
    hello = tcp and ls.handshake(port)
    ok, msg = ls.probe(port) if hello else (False, "握手失败" if tcp else "端口未连接")
    return VerifyResult(
        Status.OK if ok else Status.ERROR,
        msg + " · 请彻底退出 Codex（含托盘）后重启，再验证应用",
        evidence=(
            Evidence("TCP", str(tcp)),
            Evidence("SOCKS5", str(hello)),
            Evidence("HTTPS", msg),
        ),
    )


def plan(options):
    choices = ls.candidates()
    match = [
        c
        for c in choices
        if c["port"]
        == options.get("port", choices[0]["port"] if len(choices) == 1 else None)
    ]
    if len(match) != 1:
        raise Blocked("请选择已核验端口")
    port = match[0]["port"]
    p = discover()
    raw = p.read_bytes()
    new, diff, hosts = rewrite(raw, port)
    if not diff:
        raise Blocked("无可自动修改的端口")

    def guard():
        if (
            discover() != p
            or match[0] not in ls.candidates()
            or rewrite(raw, port)[0] != new
            or not all(ls.handshake(port, h) for h in hosts)
        ):
            raise Blocked("端口或归属已变化，请重新诊断")

    return Operation(
        "仅替换本机代理端口，需重启 Codex",
        ACTION,
        diff,
        [Edit(p, raw, new)],
        lambda: verify(port),
        guard,
    )


def restart(confirm=False):
    """Reopen only after manual exit. Use the registered application identity."""
    if confirm is not True:
        raise Blocked("请先确认重启")
    from ..win_proxy import SYSTEM

    subprocess.run(
        [
            SYSTEM / "WindowsPowerShell/v1.0/powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            """if(Get-Process Codex -ErrorAction SilentlyContinue){exit 1}; $a=@(Get-StartApps | Where-Object AppID -like 'OpenAI.Codex_*!*'); if($a.Count -ne 1){exit 2}; Start-Process ('shell:AppsFolder\\'+$a[0].AppID)""",
        ],
        check=True,
        timeout=10,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

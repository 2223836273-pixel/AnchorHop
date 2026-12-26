"""Lightweight, strictly read-only jitter & mass-timeout watcher (catch-in-the-act).

Never modifies any config, never triggers full node speedtests, never kills processes.
Samples every 60s normally and bursts to 15s for 5 minutes whenever an anomaly hits,
writing redacted rolling JSONL (max 48h / 3000 records) to BASE/doctor-backups/net-watch.jsonl.
"""

from datetime import datetime, timezone
import json
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request

import psutil

from ..core import BASE
from . import privacy, win_proxy as wp
from .profiles import proxy_stability as ps

LOG_PATH = BASE / "doctor-backups" / "net-watch.jsonl"
NORMAL_INTERVAL = 60.0
BURST_INTERVAL = 15.0
BURST_DURATION = 300.0
MAX_LINES = 3000
MAX_AGE_SECONDS = 48 * 3600


def _probe_http(url, proxy=None, timeout=5.0):
    t0 = time.perf_counter()
    try:
        handlers = (
            [urllib.request.ProxyHandler({"http": proxy, "https": proxy})]
            if proxy
            else [urllib.request.ProxyHandler({})]
        )
        opener = urllib.request.build_opener(*handlers)
        req = urllib.request.Request(url, headers={"User-Agent": "AnchorHop-Watch/1.6"})
        with opener.open(req, timeout=timeout) as r:
            return True, r.status, round((time.perf_counter() - t0) * 1000.0, 1)
    except urllib.error.HTTPError as e:
        return True, int(e.code), round((time.perf_counter() - t0) * 1000.0, 1)
    except Exception:
        return False, 0, round((time.perf_counter() - t0) * 1000.0, 1)


def _probe_cn_direct(timeout=4.0):
    t0 = time.perf_counter()
    try:
        with socket.create_connection(("223.5.5.5", 53), timeout=timeout):
            return True, round((time.perf_counter() - t0) * 1000.0, 1)
    except OSError:
        ok, _, ms = _probe_http("http://connect.rom.miui.com/generate_204", None, timeout)
        return ok, ms


def _recent_system_events(minutes=2):
    wevt = wp.SYSTEM / "wevtutil.exe"
    if not wevt.is_file():
        return {}
    ms = int(minutes) * 60 * 1000
    query = (
        "*[System[(EventID=4227 or EventID=4266 or EventID=4199 or EventID=1014) "
        f"and TimeCreated[timediff(@SystemTime) <= {ms}]]]"
    )
    try:
        out = subprocess.check_output(
            [str(wevt), "qe", "System", f"/q:{query}", "/c:10", "/f:text"],
            timeout=4,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stderr=subprocess.DEVNULL,
        ).decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return {}
    counts = {}
    for code in ("4227", "4266", "4199", "1014"):
        n = out.count(f"Event ID: {code}") + out.count(f"事件 ID: {code}")
        if n:
            counts[code] = n
    return counts


def classify_sample(sample, prev_alive=None):
    """Classify a single read-only watcher sample into (is_anomaly, verdict)."""
    cn_ok = bool(sample.get("cn_ok"))
    p7890_ok = bool(sample.get("proxy_7890_ok"))
    tun_ok = bool(sample.get("tun_ok"))
    events = sample.get("sys_events") or {}
    alive = sample.get("nodes_alive")
    total = sample.get("nodes_total") or 0

    mass_drop = (
        isinstance(prev_alive, int)
        and prev_alive >= 5
        and isinstance(alive, int)
        and alive < int(prev_alive * 0.7)
    )
    if events.get("4227") or events.get("4266"):
        return True, "疑似本地动态端口耗尽（4227/4266）"
    if not cn_ok:
        return True, "疑似公司网 / 物理链路中断"
    if mass_drop:
        return True, f"疑似大面积节点同时超时（存活 {prev_alive}→{alive}/{total}）"
    if p7890_ok and not tun_ok:
        return True, "代理端口正常，疑似 TUN 转发或路由异常"
    if not p7890_ok and not tun_ok:
        return True, "国内直连正常，疑似前置节点或固定出口超时"
    if not p7890_ok:
        return True, "代理端口 7890 探活超时"
    return False, "正常"


def take_sample(prev_fl_dropout=None, prev_alive=None, check_events=False, demo=False):
    """Capture one lightweight read-only snapshot (never mutates system or triggers speedtests)."""
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if demo:
        return dict(
            ts=ts,
            cn_ok=True,
            cn_ms=12.0,
            proxy_7890_ok=True,
            proxy_7890_ms=320.0,
            tun_ok=True,
            tun_ms=315.0,
            nodes_total=20,
            nodes_alive=20,
            nodes_timeout=0,
            relay_now="自动选节点",
            time_wait=18,
            fl_dropout=0,
            fl_dropout_delta=0,
            sys_events={},
            anomaly=False,
            verdict="正常（示例）",
        )

    mixed_port = 7890
    try:
        _, _, mixed_port = ps._controller_info()
    except Exception:
        pass

    cn_ok, cn_ms = _probe_cn_direct()
    p_ok, _, p_ms = _probe_http(
        "https://www.gstatic.com/generate_204", f"http://127.0.0.1:{mixed_port}"
    )
    t_ok, _, t_ms = _probe_http("https://www.gstatic.com/generate_204", None)

    nodes_total = nodes_alive = nodes_timeout = 0
    relay_now = ""
    try:
        px = (ps._api_request("GET", "/proxies", timeout=3.0) or {}).get("proxies") or {}
        for cand in ("订阅节点", "订阅中转"):
            if isinstance(px.get(cand), dict):
                relay_now = privacy.redact(str(px[cand].get("now") or ""))
                break
        for info in px.values():
            if not isinstance(info, dict) or "all" in info:
                continue
            if info.get("type") in ("Direct", "Reject", "RejectDrop", "Pass", "Compatible"):
                continue
            nodes_total += 1
            hist = info.get("history") or []
            if hist:
                if (hist[-1].get("delay") or 0) > 0:
                    nodes_alive += 1
                else:
                    nodes_timeout += 1
    except Exception:
        pass

    tw = None
    try:
        tw = sum(
            1 for c in psutil.net_connections("tcp") if c.status == psutil.CONN_TIME_WAIT
        )
    except (psutil.Error, OSError):
        pass

    fl_drop, _ = ps._tun_dropouts()
    drop_delta = (
        max(0, fl_drop - prev_fl_dropout)
        if isinstance(fl_drop, int) and isinstance(prev_fl_dropout, int)
        else 0
    )

    sample = dict(
        ts=ts,
        cn_ok=cn_ok,
        cn_ms=cn_ms,
        proxy_7890_ok=p_ok,
        proxy_7890_ms=p_ms,
        tun_ok=t_ok,
        tun_ms=t_ms,
        nodes_total=nodes_total,
        nodes_alive=nodes_alive,
        nodes_timeout=nodes_timeout,
        relay_now=relay_now,
        time_wait=tw,
        fl_dropout=fl_drop,
        fl_dropout_delta=drop_delta,
        sys_events={},
    )
    anomaly, verdict = classify_sample(sample, prev_alive=prev_alive)
    if anomaly or check_events:
        sample["sys_events"] = _recent_system_events(2)
        anomaly, verdict = classify_sample(sample, prev_alive=prev_alive)
    sample["anomaly"] = anomaly
    sample["verdict"] = verdict
    return sample


def append_record(sample, path=None):
    target = path or LOG_PATH
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        line = privacy.redact(json.dumps(sample, ensure_ascii=False))
        existing = []
        if target.exists():
            existing = target.read_text(encoding="utf-8", errors="replace").splitlines()
        existing.append(line)
        if len(existing) > MAX_LINES:
            existing = existing[-MAX_LINES:]
        target.write_text("\n".join(existing) + "\n", encoding="utf-8")
    except OSError:
        pass


class JitterWatcher:
    """Background daemon watcher: 60s normal, 15s burst on anomaly, strictly read-only."""

    def __init__(self, on_sample=None, demo=False, log_path=None):
        self._on_sample = on_sample
        self._demo = bool(demo)
        self._log_path = log_path or LOG_PATH
        self._stop = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self.samples_count = 0
        self.anomaly_count = 0
        self.last_sample = None
        self._burst_until = 0.0

    @property
    def running(self):
        return bool(self._thread and self._thread.is_alive())

    def start(self):
        with self._lock:
            if self.running:
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._loop, name="AnchorHop-JitterWatcher", daemon=True
            )
            self._thread.start()

    def stop(self):
        self._stop.set()
        t = self._thread
        if t and t.is_alive():
            t.join(timeout=2.0)

    def _loop(self):
        prev_drop = None
        prev_alive = None
        tick = 0
        while not self._stop.is_set():
            tick += 1
            sample = take_sample(
                prev_fl_dropout=prev_drop,
                prev_alive=prev_alive,
                check_events=(tick % 5 == 0),
                demo=self._demo,
            )
            if isinstance(sample.get("fl_dropout"), int):
                prev_drop = sample["fl_dropout"]
            if isinstance(sample.get("nodes_alive"), int) and sample["nodes_alive"] > 0:
                prev_alive = sample["nodes_alive"]
            self.samples_count += 1
            if sample.get("anomaly"):
                self.anomaly_count += 1
                self._burst_until = time.monotonic() + BURST_DURATION
            self.last_sample = sample
            if not self._demo:
                append_record(sample, self._log_path)
            if self._on_sample:
                try:
                    self._on_sample(sample)
                except Exception:
                    pass
            wait_s = (
                BURST_INTERVAL
                if time.monotonic() < self._burst_until
                else NORMAL_INTERVAL
            )
            if self._stop.wait(wait_s):
                break

"""Observe stage boundaries on the diagnostic worker only. Never record arguments."""

import sys
from time import perf_counter

from backend.anchorhop import net


def timed_health(ip, url):
    starts = {0: perf_counter()}
    current = 0

    def mark(frame, event, arg):
        nonlocal current
        if event != "call" or frame.f_back.f_code is not net.health.__code__:
            return
        name = frame.f_code.co_name
        stage = {
            "ready": 1,
            "environment": 2,
            "environment_status": 2,
            "state": 3,
            "api": 4,
            "probe": 5,
            "probe_detail": 5,
            "_probe_ex": 5,
        }.get(name)
        # First delay belongs to the relay. The first two probes are exit checks.
        if name == "api" and frame.f_locals.get("op") == "delay":
            delay_calls.append(1)
            if len(delay_calls) == 1:
                return
        if name in ("probe", "probe_detail", "_probe_ex"):
            stage = 4 if frame.f_locals.get("ip") else 5
        if stage and stage > current:
            starts[stage] = perf_counter()
            current = stage

    delay_calls = []
    previous = sys.getprofile()
    try:
        sys.setprofile(mark)
        result = net.health(ip, url)
    finally:
        sys.setprofile(previous)
    starts[6] = perf_counter()
    durations = ["—"] * 6
    for a, b in zip(starts, list(starts)[1:]):
        durations[a] = f"{(starts[b] - starts[a]) * 1000:.1f} ms"
    return result, durations

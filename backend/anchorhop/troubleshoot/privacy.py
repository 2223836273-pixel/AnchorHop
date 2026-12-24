import re

_KEEP_IP = re.compile(r"^(?:28\.|198\.1[89]\.|127\.0\.0\.1$|0\.0\.0\.0$)")


def redact(value, keep_fake_ip=False):
    s = str(value)
    for pattern, replacement in [
        (r"(?i)(?:https?|socks[45]h?)://[^\s'\"<>]+", "[地址已隐藏]"),
        (r"(?i)([\\/ ]users[\\/])[^\\/]+", r"\1***"),
        (
            r"(?i)((?:authorization|password|passwd|secret|token|api[_-]?key)[\"']?\s*[:=]\s*[\"']?(?:bearer\s+)?)[^\s,;\"']+",
            r"\1***",
        ),
        (r"(?i)bearer\s+\S+", "Bearer ***"),
        (
            r"\b\d{1,3}(?:\.\d{1,3}){3}\b",
            (lambda m: m.group(0) if _KEEP_IP.match(m.group(0)) else "[IP]")
            if keep_fake_ip
            else "[IP]",
        ),
        (r"\d{8,}|[A-Za-z0-9_-]{32,}", "***"),
    ]:
        s = re.sub(pattern, replacement, s)
    return s


def export_report(report):
    return redact(
        "\n".join(
            f"{i.title} · {i.status.label} · {i.summary}"
            + "".join(f"\n  {e.label} · {e.value}" for e in i.evidence)
            for i in report.items
        ),
        keep_fake_ip=True,
    )

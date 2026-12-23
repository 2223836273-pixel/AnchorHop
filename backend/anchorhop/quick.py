from .live import domain, proc_name
from .rules import Problem


def key(row):
    return row[0], row[1].casefold()


def targets(host, app, base):
    try:
        k, h = domain(host)
    except Problem:
        k = h = None
    try:
        p = proc_name(app)
    except Problem:
        p = None
    try:
        s = domain(base or host, True)[1] if k == "DOMAIN" else None
    except Problem:
        s = None
    if s and h != s and not h.endswith("." + s):
        s = h
    return [
        ("PAIR", p + "|" + h) if p and k == "DOMAIN" else None,
        (k, h) if h else None,
        ("DOMAIN-SUFFIX", s) if s else None,
        ("PROCESS-NAME", p) if p else None,
    ]

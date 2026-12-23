"""Public preset and screenshot-only data. No filesystem paths from a JS caller."""

import json
from dataclasses import dataclass

from .core import BASE
from .dashboard import live
from .live import apps, atomic, check_rows, readrows, write_rows
from .quick import key
from .rules import Problem

_ALLOWED = {
    "theme": ("system", "light", "dark"),
    "language": ("zh-CN", "en"),
    "landing": ("overview", "routing", "diagnostics"),
}


def _unique(items):
    if len(dict(items)) != len(items):
        raise Problem("重复字段")
    return dict(items)


def preview(raw: bytes):
    if not isinstance(raw, bytes) or len(raw) > 2048:
        raise Problem("无效预设")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise Problem("无效 JSON") from exc
    if (
        type(data) != dict
        or set(data) != {"version", *_ALLOWED}
        or type(data["version"]) != int
        or data["version"] != 1
        or any(data[k] not in allowed for k, allowed in _ALLOWED.items())
    ):
        raise Problem("预设格式不支持")
    return data


def encode_preset(data):
    raw = json.dumps(data, sort_keys=True, allow_nan=False).encode()
    preview(raw)
    return raw


def import_preset(raw, *, confirmed_preview):
    data = preview(raw)
    if not confirmed_preview or encode_preset(confirmed_preview) != encode_preset(data):
        raise Problem("请确认当前预览")
    atomic(BASE / "preset.json", encode_preset(data))
    return data


@dataclass(frozen=True)
class Session:
    demo: bool = False

    def overview(self):
        if self.demo:
            return dict(
                demo=True,
                label="演示数据",
                exit="192.0.2.8",
                rules=[["PROCESS-NAME", "Example.exe", "STATIC"]],
                apps=[("Example.exe", 1)],
                connections=[
                    (
                        "example.invalid",
                        "Example.exe",
                        "J",
                        "固定出口",
                        4096,
                        "",
                        "",
                        1024,
                        3072,
                        None,
                    )
                ],
            )
        return dict(demo=False, rules=readrows(), apps=apps(), connections=live())

    def update(self, initial, target, way):
        if self.demo or initial != readrows():
            raise Problem("演示模式或规则已改变，未写入")
        rows = [r for r in initial if key(r) != key(target)]
        if way:
            rows.append([*target, way])
        write_rows(check_rows(rows))
        return rows

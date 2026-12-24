from dataclasses import dataclass, field
from enum import Enum


class Status(str, Enum):
    OK = "ok"
    ERROR = "error"
    WARN = "warn"
    NA = "na"
    UNVERIFIED = "unverified"
    AUTH_REQUIRED = "auth_required"

    @property
    def label(self):
        return dict(zip(Status, "正常 异常 待确认 不适用 未验证 需要授权".split()))[
            self
        ]


@dataclass(frozen=True)
class Evidence:
    label: str
    value: str


@dataclass(frozen=True)
class DiffLine:
    file: str
    line: int
    old: str
    new: str


@dataclass(frozen=True)
class RepairAction:
    key: str
    title: str
    requires_admin: bool = False


@dataclass(frozen=True)
class RepairPlan:
    item_id: str
    summary: str
    actions: tuple = ()
    diffs: tuple = ()
    token: str = ""


@dataclass
class DiagnosisItem:
    item_id: str
    title: str
    status: Status
    summary: str
    evidence: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    candidates: list = field(default_factory=list)


@dataclass
class DiagnosisReport:
    items: list
    demo: bool = False


@dataclass(frozen=True)
class HistoryEntry:
    entry_id: str
    item_id: str
    timestamp: str
    summary: str
    state: str


@dataclass(frozen=True)
class VerifyResult:
    status: Status
    summary: str
    entry_id: str = ""
    evidence: tuple = ()


class Blocked(Exception):
    """Safe static message."""

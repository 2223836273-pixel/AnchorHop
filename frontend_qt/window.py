import ipaddress
import json
import os
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QFileDialog,
    QHeaderView,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
)

from backend.anchorhop import (
    control,
    core,
    dashboard,
    identity,
    lan,
    live,
    net,
    repair,
    rules,
    services,
    shortcuts,
    transfer,
)

from .design import (
    Drop,
    Map,
    Nav,
    box,
    btn,
    card,
    combo,
    field,
    label,
    monogram,
    row,
    sheet,
)

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "assets/branding"
NAMES = ["总览", "应用分流", "配置中心", "实时连接", "出口体检", "网络急救", "设置与备份"]
NAV_ICONS = [0, 1, 2, 3, 4, 8, 5]
WAYS = ["DIRECT", "STATIC", "RELAY", "STATIC_ONLY"]
ROUTES = ["直连", "链式静态", "普通订阅", "独立静态"]
THEMES = ["system", "dark", "light"]
EXAMPLES = [
    ("Studio.exe", "media.example.org", "STATIC"),
    ("Browser.exe", "docs.example.org", "RELAY"),
    ("Editor.exe", "assets.example.org", "DIRECT"),
    ("Canvas.exe", "design.example.org", "STATIC"),
    ("Notes.exe", "sync.example.org", "DIRECT"),
    ("Player.exe", "video.example.org", "RELAY"),
]
STEPS = ["本机网络", "内核握手", "代理环境", "中转节点", "固定出口", "目标站点"]
DEMO = [
    "IPv4 网络接口已启用",
    "控制器响应，代理握手成功",
    "规则模式，未发现端口冲突",
    "Relay 01  ·  延迟 42 ms",
    "192.0.2.8 与预期一致",
    "HTTP 200  ·  目标可访问",
]


def scroll(content):
    w = QScrollArea()
    w.setWidgetResizable(True)
    w.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    w.setWidget(content)
    return w


def table(headers, widths, height=49):
    from PySide6.QtCore import QSize

    w = QTableWidget(0, len(headers))
    w.setIconSize(QSize(25, 25))
    w.setHorizontalHeaderLabels(headers)
    w.verticalHeader().hide()
    w.verticalHeader().setDefaultSectionSize(height)
    w.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    w.setShowGrid(False)
    w.setEditTriggers(QAbstractItemView.NoEditTriggers)
    w.setSelectionBehavior(QAbstractItemView.SelectRows)
    w.setSelectionMode(QAbstractItemView.SingleSelection)
    for i, n in enumerate(widths):
        if n:
            w.setColumnWidth(i, n)
        else:
            w.horizontalHeader().setSectionResizeMode(i, QHeaderView.Stretch)
    w.setMinimumHeight(64)
    w.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    return w


def cell(t, i, j, val):
    item = t.item(i, j)
    if not item:
        item = QTableWidgetItem()
        t.setItem(i, j, item)
    if item.text() != val:
        item.setText(val)


def logo(size):
    w = label()
    w.setPixmap(
        QPixmap(str(ART / "anchorhop-64.png")).scaled(
            size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
    )
    return w


class Task(QThread):
    result = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.result.emit(self.fn())
        except Exception as e:  # noqa: BLE001 - GUI boundary, redact unexpected backend errors
            self.result.emit(e)


from .center import Center, QrDialog
from .doctor import Doctor


class Window(Doctor, Center, QMainWindow):
    def __init__(self, demo=False):
        super().__init__()
        self.demo = demo
        self.jobs = set()
        self.cache = []
        self.meter = control.Meter()
        self.status = ["未检测"] * 6
        self.busy = False
        self.saved = []
        self.previous = []
        self.iconcache = {}
        self.app_titles = {}
        self.app_meta_at = 0.0
        self.live_overview = {}
        self.last_diag = None
        self.total_rates = None
        self.aliases = {}
        self.sites = ["", ""]
        self.setWindowTitle("AnchorHop")
        self.setWindowIcon(
            QIcon(
                str(
                    (ROOT / "packaging/anchorhop.ico")
                    if (ROOT / "packaging/anchorhop.ico").exists()
                    else ART / "anchorhop.ico"
                )
            )
        )
        area = QApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(min(960, area.width() - 24), min(640, area.height() - 48))
        self.resize(min(1160, area.width() - 24), min(780, area.height() - 48))
        self.pref = {
            "version": 1,
            "theme": "dark" if demo else "system",
            "language": "zh-CN",
            "landing": "overview",
        }
        self.custom_names = {
            **rules.default_names(),
            "relay": "订阅节点",
            "auto": "自动选节点",
        }
        self.edit_ctx = ("combined", "Demo", "") if demo else ("draft", "draft", "")
        error = ""
        if demo:
            self.saved = [
                ["PROCESS-NAME" if i % 2 == 0 else "DOMAIN", p if i % 2 == 0 else h, w]
                for i, (p, h, w) in enumerate(EXAMPLES)
            ]
        else:
            try:
                self.edit_ctx = live.context()
                self.saved = live.readrows()
                if self.edit_ctx[0] in ("combined", "legacy", "standalone"):
                    self.custom_names = live.active_names()
                path = core.BASE / "preset.json"
                if path.exists():
                    self.pref = services.preview(path.read_bytes())
            except (OSError, ValueError, rules.Problem, TypeError):
                error = "配置读取失败，请检查本地文件"
        self.rows = [r[:] for r in self.saved]
        self.nav = [Nav(ic, t) for ic, t in zip(NAV_ICONS, NAMES)]
        for i, b in enumerate(self.nav):
            b.clicked.connect(lambda _, k=i: self.go(k))
        rail = box(
            row(logo(36), label("AnchorHop", "brand"), None, gap=8),
            label("   工作空间", "hint"),
            *self.nav[:6],
            None,
            self.nav[6],
            label("   v1.6.1   ·   by A-run", "hint"),
            gap=8,
            pad=14,
        )
        rail.setFixedWidth(202)
        rail.setObjectName("side")
        rail.setAttribute(Qt.WA_StyledBackground)
        rail.layout().insertSpacing(1, 22)
        self.stack = QStackedWidget()
        self.title = label("", "title")
        self.note = label(error, "sub")
        self.private = QCheckBox("隐私打码")
        self.private.setChecked(False)
        self.private.stateChanged.connect(lambda *_: self.render_doctor_report())
        self.badge = label(
            "演示模式（虚构数据，不读写本机配置）" if demo else "本机模式", "badge"
        )
        for fn in [
            self.overview,
            self.routing,
            self.setup,
            self.connections,
            self.diagnostics,
            self.doctor_page,
            self.settings,
        ]:
            self.stack.addWidget(fn())
        content = box(
            row(self.title, None, self.private, self.badge),
            self.stack,
            pad=22,
            gap=16,
        )
        self.setCentralWidget(row(rail, (content, 1), gap=0))
        self.theme.setCurrentIndex(THEMES.index(self.pref["theme"]))
        self.theme.currentIndexChanged.connect(self.appearance)
        QApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)
        self.apply_theme()
        self.sync_name_labels()
        self.render_rules()
        self.go(
            ["overview", "routing", "diagnostics"].index(self.pref["landing"])
            if self.pref["landing"] != "diagnostics"
            else 4
        )
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(2000)
        if demo:
            self.show_results(
                (["正常 · " + x for x in DEMO], True, ("", "Relay 01")), 0.86
            )
        self.poll()
        if not demo:
            for edit in (self.expected, self.site, *self.account):
                edit.textChanged.connect(self.invalidate)

    def current_names(self):
        defaults = rules.default_names()
        return {
            k: (self.name_fields[k].text().strip() or defaults[k])
            for k in ("profile", "static", "relay", "auto", "provider")
        }

    def route_labels(self):
        return ROUTES

    def identity_label(self):
        kind, ident, _ = self.edit_ctx
        return (
            dict(
                combined="链式组合",
                original="原始订阅 · 只读",
                standalone="独立静态 · 只读",
                legacy="旧版组合",
                draft="本地草稿",
            ).get(kind, "待确认")
            + "   /   "
            + ident[:22]
        )

    def sync_name_labels(self, *_):
        n = self.current_names()
        self.custom_names = n
        self.map.nodes = ["本机", n["relay"], n["static"]]
        self.map.update()
        labels = self.route_labels()
        cur = self.filter.currentIndex()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItems(["全部路线"] + labels)
        self.filter.setCurrentIndex(max(cur, 0))
        self.filter.blockSignals(False)
        if hasattr(self, "conn_btns"):
            self.conn_btns[1].setText(f"设为{n['static']}"[:10])
        if hasattr(self, "rt") and self.rt.rowCount() == len(self.rows):
            self.render_rules()
        if hasattr(self, "ct"):
            self.refresh()

    def apply_theme(self, *args):
        dark = (
            self.theme.currentIndex() == 1
            or self.theme.currentIndex() == 0
            and QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
        )
        self.map.dark = dark
        self.setStyleSheet(sheet(dark))
        self.map.update()

    def appearance(self, i):
        self.pref["theme"] = THEMES[i]
        self.apply_theme()
        if not self.demo:
            self.guard(lambda: core_atomic(self.pref))

    def go(self, i):
        self.stack.setCurrentIndex(i)
        self.title.setText(NAMES[i])
        for j, b in enumerate(self.nav):
            b.setChecked(i == j)
        if (
            i == 2
            and not self.demo
            and self.source.currentIndex() == 0
            and not self.local.count()
        ):
            self.reload_catalog()
        if i == 3:
            self.refresh()

    def tell(self, text):
        QMessageBox.information(self, "AnchorHop", text)

    def yes(self, text):
        return (
            QMessageBox.question(
                self, "确认操作", text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            == QMessageBox.Yes
        )

    def guard(self, fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - GUI boundary, redact unexpected backend errors
            self.error(e)

    def error(self, e):
        self.tell(
            str(e)
            if isinstance(e, rules.Problem)
            else "操作未完成。请检查格式、文件权限、客户端状态与控制器设置。"
        )

    def real(self, fn):
        if self.demo:
            self.tell("演示模式不执行本机操作。")
        else:
            self.guard(fn)

    def job(self, fn, done, quiet=False):
        if not quiet and self.busy:
            return
        if not quiet:
            self.busy = True
            self.centralWidget().setEnabled(False)
            self.badge.setText("正在处理…")
        task = Task(fn)
        self.jobs.add(task)

        def finish(v):
            if not quiet:
                self.busy = False
                self.centralWidget().setEnabled(True)
                self.badge.setText(
                    "演示模式（虚构数据，不读写本机配置）" if self.demo else "本机模式"
                )
            if isinstance(v, Exception):
                if quiet:
                    done(None)
                else:
                    self.error(v)
            else:
                self.guard(lambda: done(v))

        task.result.connect(finish, Qt.QueuedConnection)
        task.finished.connect(lambda: self.jobs.discard(task), Qt.QueuedConnection)
        task.start()

    def closeEvent(self, e):
        if self.jobs:
            self.badge.setText("等待后台任务结束…")
            self.timer.stop()
            e.ignore()
            QTimer.singleShot(400, self.close)
        elif (
            self.rows != self.saved
            and not self.demo
            and not self.yes("放弃未保存的分流修改并退出？")
        ):
            e.ignore()
            self.timer.start()
        else:
            if hasattr(self, "_stop_doctor_watcher"):
                self._stop_doctor_watcher()
            e.accept()

    def overview(self):
        self.relay_label = label(
            "节点  ·  Relay 01" if self.demo else "节点  ·  读取中", "sub"
        )
        self.btn_static = btn(
            "走固定出口",
            lambda: self.real(lambda: self.switch_exit(True)),
            "primary" if self.demo else "",
        )
        self.btn_sub = btn(
            "走订阅节点",
            lambda: self.real(lambda: self.switch_exit(False)),
        )
        self.map = Map()
        self.kpis = [label("—", "metric") for _ in range(3)]
        self.kpis[0].setText("检测中" if not self.demo else "已验证")
        metrics = row(
            *[
                (card(label(t, "sub"), v, gap=5), 1)
                for t, v in zip(
                    ["当前出口状态", "已保存分流规则", "活跃应用 / 速率"], self.kpis
                )
            ]
        )
        self.home_by = combo(["按应用", "按域名"])
        self.home_by.currentIndexChanged.connect(self.refresh)
        self.recent = table(
            ["应用 / 目标", "当前线路", "连接数", "实时速率", "累计传输"],
            [0, 126, 74, 112, 106],
            46,
        )
        return box(
            self.map,
            metrics,
            row(
                label("活跃应用", "section"),
                self.note,
                None,
                self.home_by,
                btn("全部连接  →", lambda: self.go(3), "link"),
            ),
            (self.recent, 1),
            row(
                self.btn_static,
                self.btn_sub,
                self.relay_label,
                btn("换节点", lambda: self.real(lambda: self.switch(False)), "link"),
                btn("手机扫码", lambda: self.guard(self.share_active_mobile), "link"),
                None,
                btn("前往配置", lambda: self.go(2)),
                btn("开始体检", self.start, "primary"),
            ),
        )

    def share_active_mobile(self):
        if self.demo:
            QrDialog(self, "", "链式组合", demo=True).exec()
            return
        info = live.source_info()
        if not info:
            raise rules.Problem(
                "未检测到当前正在运行的 FlClash 配置。请先启用配置，或到「配置中心」点扫码导入手机。"
            )
        p, _ = info
        raw = p.read_text("utf-8-sig")
        obj = live.profile_data(p)
        title = (
            (obj.get("x-anchorhop") or {}).get("names", {}).get("profile")
            or p.stem
            or "AnchorHop"
        )
        if not self.yes(
            f"将把当前活跃配置「{title}」转为移动端自包含配置，并在局域网开放 90 秒一次性扫码下载（含明文凭据，不经云端）。继续吗？"
        ):
            return
        body = lan.mobile_yaml(raw)
        QrDialog(self, body, title).exec()

    def sync_mode_buttons(self):
        if self.demo or not hasattr(self, "btn_static"):
            return
        ov = self.live_overview or {}
        main_choice = ov.get("main_choice", "")
        static_chain = ov.get("static_chain", "")
        sub_group = ov.get("sub_group", "")
        can_switch = bool(ov.get("main_group") and static_chain and sub_group)
        self.btn_static.setEnabled(can_switch)
        self.btn_sub.setEnabled(can_switch)
        for b, active in (
            (self.btn_static, bool(static_chain and main_choice == static_chain)),
            (self.btn_sub, bool(sub_group and main_choice == sub_group)),
        ):
            role = "primary" if active else ""
            if b.objectName() != role:
                b.setObjectName(role)
                b.style().unpolish(b)
                b.style().polish(b)

    def switch_exit(self, use_static):
        ov = self.live_overview or {}
        target = ov.get("static_chain") if use_static else ov.get("sub_group")
        if not target:
            return self.tell("请先在 FlClash 中启用 AnchorHop 链式组合配置。")

        def work():
            return net.switch_main(target)

        def done(_):
            self.invalidate()
            self.poll()

        self.job(work, done)

    def binding(self, caption):
        name = label(caption + self.identity_label(), "sub")
        if not hasattr(self, "bindings"):
            self.bindings = []
        self.bindings.append((name, caption))
        return row(
            name, None, btn("重新识别配置", lambda: self.real(self.rebind), "link")
        )

    def rebind(self):
        if self.saved != self.rows and not self.yes(
            "重新识别会放弃未保存的分流修改，继续吗？"
        ):
            return
        identity = live.context()
        data = live.readrows()
        if identity != live.context():
            raise rules.Problem("配置仍在切换，请稍后再试")
        self.edit_ctx = identity
        self.saved = data
        self.undo()
        self.invalidate()
        for name, caption in self.bindings:
            name.setText(caption + self.identity_label())

    def routing(self):
        drop = Drop()
        drop.files.connect(lambda paths: self.real(lambda: self.add_files(paths)))
        self.host = field(hint="输入域名或 IPv4")
        self.sub = QCheckBox("含子域名")
        self.rt = table(["应用或地址", "类型", "出站策略", ""], [0, 132, 155, 84], 53)
        self.dirty = label("", "sub")
        return box(
            self.binding("正在编辑   ·   "),
            drop,
            row(
                btn(
                    "选择程序文件",
                    lambda: self.real(
                        lambda: self.add_files(
                            QFileDialog.getOpenFileNames(
                                self, "选择程序", "", "程序 (*.exe *.lnk)"
                            )[0]
                        )
                    ),
                ),
                btn("从运行进程添加", lambda: self.real(self.process)),
                (self.host, 1),
                self.sub,
                btn("添加", lambda: self.guard(self.add_domain)),
            ),
            (self.rt, 1),
            row(
                self.dirty,
                None,
                btn("恢复上次保存前", lambda: self.guard(self.restore_rows)),
                btn("撤销未保存", self.undo),
                btn("保存并应用分流", lambda: self.real(self.save), "primary"),
            ),
        )

    def render_rules(self):
        self.rt.setRowCount(0)
        self.rt.setRowCount(len(self.rows))
        for i, (k, v, w) in enumerate(self.rows):
            cell(self.rt, i, 0, v)
            if v in self.iconcache:
                self.rt.item(i, 0).setIcon(self.iconcache[v])
            else:
                self.rt.item(i, 0).setIcon(monogram(v))
            self.rt.setCellWidget(i, 1, row(label(live.KINDS[k], "tag"), None))
            c = combo(self.route_labels())
            c.setCurrentIndex(WAYS.index(w))
            c.currentIndexChanged.connect(lambda j, n=i: self.policy(n, j))
            self.rt.setCellWidget(i, 2, row(c, pad=6))
            self.rt.setCellWidget(
                i, 3, row(btn("移除", lambda n=i: self.remove(n), "link"))
            )
        self.policy()

    def policy(self, i=None, j=None):
        if i is not None:
            self.rows[i][2] = WAYS[j]
        self.dirty.setText(
            f"{len(self.rows)} 条规则  ·  "
            + ("待保存" if self.saved != self.rows else "已保存")
        )
        self.kpis[1].setText(str(len(self.saved)))

    def undo(self):
        self.rows = [r[:] for r in self.saved]
        self.render_rules()

    def remove(self, i):
        self.rows.pop(i)
        self.render_rules()

    def restore_rows(self):
        data = (
            self.previous
            if self.demo
            else json.loads(
                live.storage(self.edit_ctx).with_suffix(".previous").read_bytes()
            )
        )
        self.rows = live.check_rows(data)
        self.render_rules()

    def save(self):
        if live.readrows() != self.saved:
            raise rules.Problem("配置已被其他实例修改，请重新打开。")
        live.write_rows(self.rows, self.edit_ctx)
        self.edit_ctx = live.context()
        self.saved = [r[:] for r in self.rows]
        self.policy()
        info = live.source_info()
        obj = live.profile_data(info[0]) if info else {}
        is_inline = any(
            (obj.get("rule-providers") or {}).get(n, {}).get("type") == "inline"
            for n, _, _ in live.bins(obj)
        ) if obj else False
        self.tell(
            (
                "已写入配置文件。请在 FlClash「配置」页切换一下其他配置再切回当前配置（重新应用一次），新分流即刻生效。"
                if is_inline
                else "已写入分流规则，请用新连接验证。"
            )
            if info and live.linked(obj)
            else "已本地保存。请在配置中心页生成并导入配置后生效。"
        )

    def add(self, k, v, way="STATIC"):
        self.rows = live.check_rows(self.rows + [[k, v, way]])
        self.render_rules()

    def add_domain(self):
        self.add(*live.domain(self.host.text(), self.sub.isChecked()))
        self.host.clear()

    def process(self):
        v, ok = QInputDialog.getItem(
            self, "运行进程", "选择程序", [p for p, _ in live.apps()], 0, False
        )
        if ok:
            self.add("PROCESS-NAME", live.proc_name(v))

    def add_files(self, paths):
        errors = []
        for f in paths:
            try:
                v, (_, ic, index, _) = identity.resolve_file(f)
                data = identity.icon_png(ic, index)
                if data:
                    pic = QPixmap()
                    pic.loadFromData(data)
                    self.iconcache[v] = QIcon(pic)
                self.add("PROCESS-NAME", v)
            except rules.Problem as e:
                errors.append(str(e))
            except (OSError, ValueError, TypeError, RuntimeError):
                errors.append("识别失败，请从运行进程添加。")
        if errors:
            self.tell("\n".join(dict.fromkeys(errors)))

    def setup(self):
        self.account = [
            field(i in [0, 4], t)
            for i, t in enumerate(
                ["HTTPS 订阅链接", "IPv4 地址", "端口", "账号", "密码"]
            )
        ]
        self.name_fields = {
            "profile": field(hint="如：办公专线（显示在 FlClash 配置列表与文件名）"),
            "static": field(hint="默认：固定出口（静态独享 IP 节点名）"),
            "relay": field(hint="默认：订阅中转（第一跳中转切换开关）"),
            "auto": field(hint="默认：自动切换（中转故障自动测速子组）"),
            "provider": field(hint="默认：订阅节点池（订阅节点列表容器）"),
        }
        init_names = (
            {
                "profile": "办公专线",
                "static": "固定出口",
                "relay": "订阅节点",
                "auto": "自动选节点",
                "provider": "订阅节点池",
            }
            if self.demo
            else self.custom_names
        )
        for k, w in self.name_fields.items():
            w.setText(init_names[k])
        self.name_fields["static"].textChanged.connect(self.sync_name_labels)
        self.name_fields["relay"].textChanged.connect(self.sync_name_labels)

        self.protocol = combo(["SOCKS5", "HTTP"])
        self.strategy = combo(["故障切换", "延迟优选", "手动指定"])
        self.plan = combo(["订阅分流 + 自定义规则", "基础分流 + 自定义规则"])
        self.filters = field(hint="以 | 分隔，过滤如“剩余流量/到期”提示条")
        self.filters.setText(rules.DEFAULT_FILTER)
        self.manual = field(hint="仅选择“手动指定”策略时填写准确节点名")
        self.paste = QPlainTextEdit()
        self.paste.setPlaceholderText("粘贴多行代理信息，识别后自动清空")
        self.paste.setFixedHeight(64)
        self.paste.textChanged.connect(self.parse)
        if self.demo:
            for w, v in zip(
                self.account, ["demo", "192.0.2.8", "1080", "example", "demo-pass"]
            ):
                w.setText(v)
        return self.center()

    def parse(self):
        text = self.paste.toPlainText()
        if not text:
            return
        try:
            proto, data = transfer.smart(text, self.protocol.currentText().lower())
        except (ValueError, KeyError, rules.Problem):
            return
        self.protocol.setCurrentText(proto.upper())
        for w, v in zip(self.account[1:], data):
            w.setText(v)
        self.paste.clear()

    def load_yaml(self):
        f = QFileDialog.getOpenFileName(self, "读取配置", "", "YAML (*.yaml *.yml)")[0]
        if f:
            data = limited(f).decode("utf-8-sig")
            fields, proto, strategy, filters, manual, names = rules.restore_detail(
                data, fallback_profile=Path(f).stem
            )
            rules.build(fields, None, proto, strategy, filters, manual, names=names)
            self.source.setCurrentIndex(2)
            self.protocol.setCurrentText(proto.upper())
            self.strategy.setCurrentIndex(strategy)
            self.filters.setText(filters)
            self.manual.setText(manual)
            for k, w in self.name_fields.items():
                w.setText(names[k])
            for w, v in zip(self.account, fields):
                w.setText(v)
            self.sync_name_labels()

    def snapshot(self):
        return {
            "account": [
                w.text().strip() if i or self.source.currentIndex() == 2 else ""
                for i, w in enumerate(self.account)
            ],
            "rules": self.rows,
            "sites": self.sites,
            "aliases": self.aliases,
            "preset": self.plan.currentIndex(),
            "options": [
                self.protocol.currentText().lower(),
                self.strategy.currentIndex(),
                self.filters.text(),
                self.manual.text(),
            ],
            "names": self.current_names(),
            "scenes": self.current_scenes(),
            "enable_scenes": self.rule_mode.currentIndex() == 1,
            "quic_reject": self.quic_opt.isChecked(),
        }

    def connections(self):
        self.search = field(hint="搜索连接")
        self.filter = combo(["全部路线"] + ROUTES)
        self.paused = btn("暂停", self.pause)
        self.paused.setCheckable(True)
        self.ct = table(
            ["应用", "目标地址", "出站", "实时速率", "累计传输"], [0, 0, 112, 124, 111]
        )
        self.conn_note = label("", "sub")
        self.private.toggled.connect(self.on_privacy_changed)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        self.conn_btns = [
            btn(t, lambda i=i: self.real(lambda: self.action(i)))
            for i, t in enumerate(["设直连", "设固定出口", "修复重连"])
        ]
        return box(
            row(
                (self.search, 1),
                self.filter,
                self.paused,
                btn("控制器设置", lambda: self.real(self.prepare)),
            ),
            (self.ct, 1),
            row(
                self.conn_note,
                None,
                *self.conn_btns,
            ),
        )

    def on_privacy_changed(self, *_):
        self.refresh()
        if self.last_diag:
            self.show_results(*self.last_diag)
        else:
            self.sync_live_map()

    def friendly_app(self, proc):
        if not proc:
            return "未识别进程"
        k = proc.casefold()
        if proc in self.aliases:
            return self.aliases[proc]
        if k in self.app_titles and self.app_titles[k]:
            return self.app_titles[k]
        return proc

    def app_icon(self, proc, display):
        if self.private.isChecked():
            return monogram("•")
        k = proc.casefold()
        if proc in self.iconcache:
            return self.iconcache[proc]
        if k in self.iconcache:
            return self.iconcache[k]
        return monogram(display or proc or "?")

    def sync_live_map(self):
        if self.demo or self.last_diag:
            return
        ov = self.live_overview or {}
        private = self.private.isChecked()
        if not ov:
            self.map.state = "未连接"
            self.map.node_states = ["pass", "idle", "idle"]
            self.map.details = ["Windows · 本机", "控制器未连接", "请启动 FlClash"]
            self.kpis[0].setText("未连接")
            self.map.update()
            return
        mode = ov.get("mode", "rule")
        tun = ov.get("tun", False)
        relay = ov.get("relay_node", "")
        main_choice = ov.get("main_choice", "")
        cand = ov.get("candidate_ip", "")
        if cand and not self.expected.text().strip():
            self.expected.setPlaceholderText(f"候选：{cand}（留空自动比对）")
        local_ok = mode == "rule"
        local_text = (
            ("规则模式 · TUN 已接管" if tun else "规则模式 · 系统代理")
            if local_ok
            else f"{mode} 模式 · 未走规则"
        )
        relay_text = (
            "••••••"
            if private and relay
            else (relay[:22] if relay else "直连 / 无中转")
        )
        exit_text = (
            "••••••"
            if private
            else (
                main_choice[:22]
                if main_choice
                else (f"候选 · •••.{cand.split('.')[-1]}" if cand else "点击开始体检")
            )
        )
        self.map.state = "运行中" if local_ok else "非规则模式"
        self.map.node_states = [
            "pass" if local_ok else "fail",
            "pass" if relay else "idle",
            "pass" if local_ok and (main_choice or cand) else "idle",
        ]
        self.map.details = [local_text, relay_text, exit_text]
        self.kpis[0].setText("规则运行" if local_ok else f"{mode} 模式")
        self.map.update()

    def pause(self):
        self.paused.setText("继续" if self.paused.isChecked() else "暂停")

    def prepare(self):
        if self.yes(
            "请正常退出 FlClash。将备份偏好设置并启用本机控制器，完成后请重启客户端。"
        ):
            self.job(
                control.prepare,
                lambda _: self.tell("已写入控制器设置，请重新启动 FlClash。"),
            )

    def poll(self):
        if (
            self.paused.isChecked()
            or self.jobs
            or self.stack.currentIndex() not in [0, 3]
        ):
            return
        if self.demo:
            self.cache = [
                (
                    h,
                    p,
                    "DJRS"[WAYS.index(w)],
                    "",
                    (i + 2) * 835440,
                    "",
                    "",
                    0,
                    0,
                    (4362, 187320),
                )
                for i, (p, h, w) in enumerate(EXAMPLES)
            ]
            self.total_rates = (26172, 1123920)
            self.refresh()
            return

        def update(result):
            doc, meta, ov, resolved = result or (None, {}, {}, None)
            if resolved:
                for k, (title, png) in resolved.items():
                    if title:
                        self.app_titles[k] = title
                    if png:
                        pic = QPixmap()
                        if pic.loadFromData(png):
                            self.iconcache[k] = QIcon(pic)
            self.live_overview = ov or {}
            relay = (ov or {}).get("relay_node", "")
            self.relay_label.setText(
                "节点  ·  "
                + (
                    "••••"
                    if self.private.isChecked() and relay
                    else (relay[:18] or ("未连接" if not doc else "无中转"))
                )
            )
            self.sync_mode_buttons()
            selected = self.ct.currentRow()
            old = (
                self.raw[self.filtered[selected]].get("id")
                if selected >= 0 and hasattr(self, "raw")
                else None
            )
            self.raw = doc.get("connections") or [] if doc else []
            if doc:
                rates, self.total_rates = self.meter.change(doc, time.monotonic())
                self.cache = dashboard.from_live(doc, rates, meta)
            else:
                self.total_rates = None
                self.cache = []
            self.note.setText("" if doc else "控制器未连接")
            self.sync_live_map()
            self.refresh()
            if old:
                idx = next(
                    (
                        j
                        for j, k in enumerate(self.filtered)
                        if self.raw[k].get("id") == old
                    ),
                    -1,
                )
                pos = self.ct.verticalScrollBar().value()
                self.ct.setCurrentCell(idx, 0)
                self.ct.verticalScrollBar().setValue(pos)

        def poll_live():
            doc = control.read_api("/connections")
            meta = live.metadata() if doc else {}
            ov = {}
            if doc:
                try:
                    ov = net.active_overview()
                except (ValueError, OSError, rules.Problem):
                    ov = {}
            resolved = None
            now_t = time.monotonic()
            if doc and now_t - self.app_meta_at > 30:
                self.app_meta_at = now_t
                needed = {
                    (
                        (c.get("metadata") or {}).get("process")
                        or (c.get("metadata") or {}).get("processPath")
                        or ""
                    )
                    .replace("\\", "/")
                    .split("/")[-1]
                    .casefold()
                    for c in (doc.get("connections") or [])
                } - {"", *self.app_titles}
                if needed:
                    paths = identity.process_paths()
                    resolved = {}
                    for proc_key in needed:
                        exe_path = paths.get(proc_key)
                        if not exe_path:
                            continue
                        title = identity.description(exe_path) or ""
                        png = identity.icon_png(exe_path, 0)
                        resolved[proc_key] = (title, png)
            return doc, meta, ov, resolved

        self.job(poll_live, update, True)

    def refresh(self, *_):
        private = self.private.isChecked()
        if private and not self.demo:
            self.relay_label.setText("节点  ·  ••••")
        self.search.setEnabled(not private)
        if private and self.search.text():
            self.search.clear()
        groups_by_app = dashboard.group(self.cache, 1)
        if self.note.text():
            self.kpis[2].setText("—")
        else:
            down = (
                dashboard.size(self.total_rates[1]) + "/s"
                if self.total_rates
                else "0 B/s"
            )
            self.kpis[2].setText(f"{len(groups_by_app)} 应用 · ↓ {down}")
        self.filtered = []
        self.ct.setCurrentCell(-1, -1)
        for i, r in enumerate(self.cache):
            if (
                not private
                and self.search.text().casefold() not in " ".join(r[:2]).casefold()
            ):
                continue
            if (
                self.filter.currentIndex()
                and r[2] != " DJRS"[self.filter.currentIndex()]
            ):
                continue
            self.filtered.append(i)
        self.conn_note.setText(self.note.text() or f"{len(self.filtered)} 条连接")

        tag_map = {
            "D": ("直连", "good"),
            "J": ("链式静态", "badge"),
            "S": ("独立静态", "badge"),
            "R": ("普通订阅", "tag"),
            "M": ("混合线路", "warn"),
            "X": ("已拦截", "error"),
            "P": ("其他代理", "tag"),
        }

        # Home aggregated active apps / domains table
        by_app = self.home_by.currentIndex() == 0 if hasattr(self, "home_by") else True
        home_groups = (
            groups_by_app if by_app else dashboard.group(self.cache, 0)
        )[:15]
        h_pos = self.recent.verticalScrollBar().value()
        self.recent.setUpdatesEnabled(False)
        self.recent.setRowCount(len(home_groups))
        for i, (key_name, code, peers, total_bytes, members) in enumerate(home_groups):
            if private:
                disp = "••••••"
            elif by_app:
                friendly = self.friendly_app(key_name)
                disp = (
                    f"{friendly}（{key_name}）"
                    if friendly.casefold() != key_name.casefold()
                    else key_name
                )
            else:
                disp = key_name
            tag_text, tag_role = tag_map.get(code, ("待确认", "tag"))
            rate_sum = sum(sum(m[-1]) for m in members if m[-1])
            cell(self.recent, i, 0, disp)
            self.recent.item(i, 0).setIcon(
                self.app_icon(key_name, disp) if by_app else monogram("•" if private else disp)
            )
            self.recent.setCellWidget(i, 1, row(label(tag_text, tag_role), None))
            cell(self.recent, i, 2, str(len(members)))
            cell(
                self.recent,
                i,
                3,
                (dashboard.size(rate_sum) + "/s") if rate_sum > 0 else "—",
            )
            cell(self.recent, i, 4, dashboard.size(total_bytes))
        self.recent.verticalScrollBar().setValue(h_pos)
        self.recent.setUpdatesEnabled(True)

        # Connections detail table
        pos = self.ct.verticalScrollBar().value()
        self.ct.setUpdatesEnabled(False)
        self.ct.setRowCount(len(self.filtered))
        for i, k in enumerate(self.filtered):
            r = self.cache[k]
            name = "••••••" if private else self.friendly_app(r[1])
            host = "••••••" if private else r[0]
            tag_text = tag_map.get(r[2], ("未能确认", "tag"))[0]
            cell(self.ct, i, 0, name)
            self.ct.item(i, 0).setIcon(self.app_icon(r[1], name))
            cell(self.ct, i, 1, host)
            cell(self.ct, i, 2, tag_text)
            cell(self.ct, i, 3, dashboard.size(sum(r[-1])) + "/s" if r[-1] else "—")
            cell(self.ct, i, 4, dashboard.size(r[4]))
        self.ct.verticalScrollBar().setValue(pos)
        self.ct.setUpdatesEnabled(True)

    def action(self, i):
        idx = self.ct.currentRow()
        if idx < 0:
            raise rules.Problem("请先选中连接。")
        r = self.raw[self.filtered[idx]]
        k, v = live.domain(repair.endpoint(r)[1])
        if i < 2:
            if self.private.isChecked() and not self.yes(
                "分流页会显示此连接的目标地址，继续吗？"
            ):
                return
            self.rows = live.check_rows(
                [x for x in self.rows if x[:2] != [k, v]] + [[k, v, WAYS[i]]]
            )
            self.go(1)
            self.render_rules()
        elif self.yes("仅断开所选连接的旧指纹，应用需要自行重连。"):
            fp = repair.fingerprint(r)
            self.job(lambda: repair.disconnect([(k, v)], {fp}), self.tell)

    def diagnostics(self):
        self.expected = field(hint="预期出口 IPv4")
        self.site = field(hint="目标 HTTPS 主页（选填）")
        if self.demo:
            self.expected.setText("192.0.2.8")
            self.site.setText("https://example.org")
        self.results = []
        steps = []
        for i, t in enumerate(STEPS):
            tag = label("未检测", "tag")
            msg = label("等待开始", "sub")
            msg.setWordWrap(True)
            timing = label("—", "sub")
            self.results.append((tag, msg, timing))
            steps.append(
                card(
                    row(
                        label(f"0{i + 1}", "badge"),
                        label(t, "section"),
                        (msg, 1),
                        timing,
                        tag,
                    )
                )
            )
        return box(
            self.binding("检测对象   ·   "),
            row(
                (self.expected, 1),
                (self.site, 1),
                btn("开始六段体检", self.start, "primary"),
            ),
            (scroll(box(*steps, None, gap=9)), 1),
            row(
                btn("更换中转", lambda: self.real(lambda: self.switch(False))),
                btn("切回规则模式", lambda: self.real(lambda: self.switch(True))),
                btn("控制器设置", lambda: self.real(self.prepare)),
                btn("前往网络急救", lambda: self.go(5)),
                None,
                btn("复制脱敏诊断信息", self.copy_report),
            ),
        )

    def start(self):
        self.go(4)
        if self.demo:
            return self.show_results(
                (["正常 · " + x for x in DEMO], True, ("", "Relay 01")), 0.86
            )
        if live.context() != self.edit_ctx:
            return self.tell("配置已变化，请点击重新识别配置再体检。")
        ip = self.expected.text().strip() or self.account[1].text().strip()
        url = self.site.text().strip()
        if ip:
            try:
                ipaddress.IPv4Address(ip)
            except ValueError:
                return self.tell("请检查预期 IPv4。")
        if url and not rules.https(url):
            return self.tell("请填写 HTTPS 主页。")
        if ip:
            self.expected.setText(ip)
        if not self.yes(
            "将检测本机控制器、代理链路并请求外部 IP 检测服务与指定站点，继续吗？"
        ):
            return
        for tag, msg, t in self.results:
            tag.setText("检测中")
            msg.clear()
            t.clear()
        self.map.state = "检测中"
        self.kpis[0].setText("检测中")
        from .timing import timed_health

        def run():
            try:
                return timed_health(ip, url)
            except (OSError, ValueError, rules.Problem, RuntimeError):
                return (["异常 · 请检查输入与控制器设置"] * 6, False, None), ["—"] * 6

        self.job(run, lambda res: self.show_results(*res))

    def show_results(self, result, elapsed):
        self.last_diag = (result, elapsed)
        lines, ok, before = result
        private = self.private.isChecked()
        self.status = []
        for i, (s, (tag, msg, t)) in enumerate(zip(lines, self.results)):
            value = net.check_status(s)
            self.status.append(value)
            tag.setText(value)
            tag.setObjectName(
                {"通过": "good", "失败": "error", "不适用": "sub", "未检测": "sub"}.get(
                    value, "warn"
                )
            )
            tag.style().unpolish(tag)
            tag.style().polish(tag)
            detail = s.partition(" · ")[2] or "检查前序项目或填写检测目标"
            if private and i in (3, 4) and not self.demo:
                detail = "隐私打码中（状态：" + value + "）"
            msg.setText(detail)
            t.setText(
                (["8", "21", "6", "42", "528", "255"][i] + " ms")
                if self.demo
                else (elapsed[i] if isinstance(elapsed, list) else "—")
            )

        def to_node_state(st):
            return {
                "通过": "pass",
                "失败": "fail",
                "待确认": "warn",
            }.get(st, "idle")

        local_st = (
            "fail"
            if "失败" in (self.status[0], self.status[1], self.status[2])
            else "warn"
            if "待确认" in (self.status[0], self.status[1], self.status[2])
            else "pass"
            if self.status[0] == "通过" and self.status[1] == "通过" and self.status[2] == "通过"
            else "idle"
        )
        relay_st = to_node_state(self.status[3])
        exit_st = to_node_state(self.status[4])
        self.map.node_states = [local_st, relay_st, exit_st]
        if ok:
            self.map.state = "已验证"
        elif "失败" in self.status[:5]:
            self.map.state = "链路异常"
        elif self.status[4] == "通过":
            self.map.state = "正常"
        else:
            self.map.state = "待确认"
        self.kpis[0].setText(self.map.state)
        relay_name = (
            (before[1] if before else "")
            or (self.live_overview or {}).get("relay_node", "")
        )
        relay_disp = (
            "••••••"
            if private and relay_name
            else (
                relay_name[:22]
                if relay_name
                else ("不适用 / 无中转" if self.status[3] == "不适用" else "未连通")
            )
        )
        exit_raw = lines[4].partition(" · ")[2]
        exit_disp = (
            "••••••"
            if private
            else (
                (self.expected.text() or self.account[1].text() or exit_raw[:24])
                if ok
                else exit_raw[:24] or "待确认"
            )
        )
        self.map.details = [
            "Windows · 已接管" if local_st == "pass" else lines[2].partition(" · ")[2][:22] or "Windows",
            relay_disp,
            exit_disp,
        ]
        self.map.update()

    def switch(self, mode):
        if not mode and live.context()[0] not in ("legacy", "combined"):
            return self.tell("请先选择链式组合配置。")

        def choose(old):
            target = None
            if not mode:
                target, ok = QInputDialog.getItem(
                    self, "更换中转", "选择中转节点", list(old[4]), 0, False
                )
                if not ok:
                    return
            if self.yes("确认修改 FlClash 当前线路设置？"):
                self.job(lambda: net.switch(old, target), lambda _: self.invalidate())

        self.job(net.state, choose)

    def invalidate(self):
        self.last_diag = None
        self.map.state = "未检测"
        self.map.node_states = ["idle", "idle", "idle"]
        self.kpis[0].setText("未检测")
        self.map.details = ["Windows", "等待检测", "等待检测"]
        self.map.update()
        self.status = ["未检测"] * 6
        for tag, msg, t in self.results:
            tag.setText("未检测")
            tag.setObjectName("tag")
            tag.style().unpolish(tag)
            tag.style().polish(tag)
            msg.setText("请重新检测")
            t.clear()

    def copy_report(self):
        text = (
            "AnchorHop 1.6.1"
            + (" • DEMO" if self.demo else "")
            + "\n"
            + "\n".join(t + "  " + s for t, s in zip(STEPS, self.status))
        )
        if self.yes(text + "\n\n仅复制上述状态？"):
            QApplication.clipboard().setText(text)

    def settings(self):
        self.theme = combo(["跟随系统", "深色", "浅色"])
        return scroll(
            box(
                card(row(label("外观主题", "section"), None, self.theme)),
                card(
                    label("桌面集成", "section"),
                    row(
                        *[
                            btn(
                                t + "桌面快捷方式",
                                lambda a=a: self.real(lambda: self.shortcut(a)),
                            )
                            for t, a in zip(
                                ["创建", "修复", "移除"], ["create", "repair", "remove"]
                            )
                        ],
                        None,
                    ),
                    label(
                        "请先将便携版放在固定目录。移动目录后，请修复快捷方式。", "sub"
                    ),
                ),
                card(
                    label("预设与迁移", "section"),
                    row(
                        *[
                            btn(t, lambda i=i: self.real(lambda: self.migrate(i)))
                            for i, t in enumerate(
                                [
                                    "导出预设",
                                    "导入预设",
                                    "导出加密包",
                                    "导入加密包",
                                    "私人配置目录",
                                ]
                            )
                        ],
                        None,
                    ),
                    label(
                        "预设仅保存外观、语言与起始页。迁移包包含凭据，请单独保管口令。",
                        "sub",
                    ),
                ),
                card(
                    row(
                        logo(48),
                        label("AnchorHop v1.6.1  ·  by A-run", "section"),
                        None,
                        btn("开源许可", self.licenses, "link"),
                    ),
                    label(
                        "非官方 FlClash 伴侣，不提供订阅或节点。配置保存在本机。", "sub"
                    ),
                    label(
                        "订阅和体检会联网。控制器设置会备份并修改客户端偏好。", "sub"
                    ),
                ),
                None,
            )
        )

    def licenses(self):
        path = ROOT / "THIRD_PARTY_NOTICES.md"
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def shortcut(self, a):
        if a == "remove" and not self.yes("移除 AnchorHop 桌面快捷方式？"):
            return
        shortcuts.manage(a)
        self.tell("快捷方式操作已完成。")

    def migrate(self, i):
        if i == 4:
            core.BASE.mkdir(parents=True, exist_ok=True)
            os.startfile(core.BASE)
            return
        load = i % 2
        name = "preset.json" if i < 2 else "AnchorHop.ahp"
        fn = QFileDialog.getOpenFileName if load else QFileDialog.getSaveFileName
        f = fn(
            self,
            "选择文件",
            "" if load else name,
            "JSON (*.json)" if i < 2 else "AnchorHop (*.ahp)",
        )[0]
        if not f:
            return
        if i == 0:
            return exclusive(f, services.encode_preset(self.pref))
        if i == 1:
            raw = limited(f)
            d = services.preview(raw)
            if self.yes("预览设置\n" + json.dumps(d, indent=2)) and self.yes(
                "确认应用这份预设？"
            ):
                self.pref = services.import_preset(raw, confirmed_preview=d)
                self.theme.setCurrentIndex(THEMES.index(d["theme"]))
            return
        pwd, ok = QInputDialog.getText(
            self, "加密迁移", "迁移口令（至少 10 位）", QLineEdit.Password
        )
        if not ok:
            return
        if i == 2:
            again, ok = QInputDialog.getText(
                self, "加密迁移", "再次输入口令", QLineEdit.Password
            )
            if not ok:
                return
            if pwd != again:
                raise rules.Problem("口令不一致")
            data = self.snapshot()
            self.job(lambda: transfer.seal(data, pwd), lambda blob: exclusive(f, blob))
        else:
            raw = limited(f)
            self.job(lambda: transfer.unseal(raw, pwd), self.restore_data)

    def restore_data(self, d):
        if not self.yes(
            f"覆盖表单和编辑中的 {len(d['rules'])} 条迁入规则？确认后仍需手动保存。"
        ):
            return
        self.source.setCurrentIndex(2 if d["account"][0] else 0)
        self.reset_source()
        for w, v in zip(self.account, d["account"]):
            w.setText(v)
        proto, index, filters, manual = d["options"]
        self.protocol.setCurrentText(proto.upper())
        self.strategy.setCurrentIndex(index)
        self.filters.setText(filters)
        self.manual.setText(manual)
        if "names" in d:
            restored_names = rules.normalize_names(d["names"])
            for k, w in self.name_fields.items():
                w.setText(restored_names[k])
            self.sync_name_labels()
        if "scenes" in d:
            restored_scenes = rules.normalize_scenes(d["scenes"])
            for k, w in self.scene_combos.items():
                w.blockSignals(True)
                w.setCurrentIndex(rules.SCENE_POLICIES.index(restored_scenes[k]))
                w.blockSignals(False)
        if "enable_scenes" in d:
            self.rule_mode.setCurrentIndex(1 if d["enable_scenes"] else 0)
        if "quic_reject" in d:
            self.quic_opt.setChecked(bool(d["quic_reject"]))
        if any(k in d for k in ("scenes", "enable_scenes", "quic_reject")):
            self.save_scenes()
        self.aliases = d["aliases"]
        self.sites = d["sites"]
        self.plan.setCurrentIndex(d["preset"])
        self.rows = d["rules"]
        self.render_rules()
        self.go(1)


def limited(path):
    if Path(path).stat().st_size > rules.LIMIT:
        raise rules.Problem("文件过大。")
    return Path(path).read_bytes()


def exclusive(path, raw):
    with open(path, "xb") as f:
        f.write(raw)
    if Path(path).read_bytes() != raw:
        raise rules.Problem("回读失败")


def core_atomic(pref):
    live.atomic(core.BASE / "preset.json", services.encode_preset(pref))

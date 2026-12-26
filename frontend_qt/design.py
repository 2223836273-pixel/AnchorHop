from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def label(text="", role=""):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(role)
    return w


def btn(t, fn, role=""):
    b = QPushButton(t)
    b.setCursor(Qt.PointingHandCursor)
    b.setObjectName(role)
    b.clicked.connect(lambda: fn())
    return b


def field(hide=False, hint=""):
    w = QLineEdit()
    w.setPlaceholderText(hint)
    if hide:
        w.setEchoMode(QLineEdit.Password)
    return w


def combo(values):
    w = Choice()
    w.addItems(values)
    return w


def box(*widgets, row=False, card=False, gap=12, pad=0):
    w = QFrame() if card else QWidget()
    if card:
        w.setObjectName("card")
        pad = 18
    l = (QHBoxLayout if row else QVBoxLayout)(w)
    l.setSpacing(gap)
    l.setContentsMargins(pad, pad, pad, pad)
    for v in widgets:
        if v is None:
            l.addStretch()
        elif isinstance(v, tuple):
            l.addWidget(*v)
        else:
            l.addWidget(v)
    return w


def row(*items, **kw):
    return box(*items, row=True, **kw)


def card(*items, **kw):
    return box(*items, card=True, **kw)


# Navigation glyphs use a 24-unit coordinate system.
def glyph(p, i, x, y, color, scale=1):
    p.save()
    p.translate(x, y)
    p.scale(scale, scale)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)

    def line(a, b, c, d):
        p.drawLine(a, b, c, d)

    def circle(a, b, r):
        p.drawEllipse(QPointF(a, b), r, r)

    if i == 0:
        for a in [3, 14]:
            for b in [3, 14]:
                p.drawRoundedRect(QRectF(a, b, 7, 7), 1.5, 1.5)
    if i == 1:
        for a, b in [(5, 18), (5, 5), (19, 5)]:
            circle(a, b, 2.6)
        line(5, 8, 5, 15)
        path = QPainterPath(QPointF(5, 15))
        path.cubicTo(6, 8, 18, 16, 19, 8)
        p.drawPath(path)
    if i == 2:
        for b, a in [(5, 9), (12, 16), (19, 7)]:
            line(3, b, a - 3, b)
            circle(a, b, 2.6)
            line(a + 3, b, 21, b)
    if i == 3:
        for a, b in zip(
            [(2, 12), (7, 12), (10, 4), (14, 20), (17, 12)],
            [(7, 12), (10, 4), (14, 20), (17, 12), (22, 12)],
        ):
            line(*a, *b)
    if i == 4:
        p.drawArc(2, 3, 20, 20, -25 * 16, 230 * 16)
        line(12, 14, 17, 8)
        circle(12, 14, 1)
    if i == 5:
        circle(12, 12, 8)
        circle(12, 12, 3)
        p.translate(12, 12)
        for _ in range(8):
            line(0, 8, 0, 10)
            p.rotate(45)
    if i == 6:
        p.drawRoundedRect(QRectF(2, 3, 20, 14), 2, 2)
        line(12, 17, 12, 21)
        line(7, 21, 17, 21)
    if i == 7:
        circle(12, 12, 10)
        circle(12, 12, 4)
    if i == 8:
        path = QPainterPath(QPointF(12, 2.5))
        path.lineTo(20, 5.8)
        path.lineTo(20, 12.2)
        path.cubicTo(20, 17.2, 16.2, 20.4, 12, 21.8)
        path.cubicTo(7.8, 20.4, 4, 17.2, 4, 12.2)
        path.lineTo(4, 5.8)
        path.closeSubpath()
        p.drawPath(path)
        line(12, 8.2, 12, 15.8)
        line(8.2, 12, 15.8, 12)
    p.restore()


class Nav(QPushButton):
    def __init__(self, i, title):
        super().__init__(title)
        self.i = i
        self.setCheckable(True)
        self.setObjectName("nav")
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        glyph(p, self.i, 14, 11, self.palette().buttonText().color(), 0.87)


class Map(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(174)
        self.setMaximumHeight(212)
        self.dark = True
        self.state = "未检测"
        self.nodes = ["本机", "中转节点", "固定出口"]
        self.details = ["Windows", "等待连接", "等待检测"]
        self.node_states = ["idle", "idle", "idle"]

    def _color(self, st, idx):
        dark = self.dark
        if st == "pass":
            return (
                ["#38bdf8", "#34c8ed", "#2dd4bf"]
                if dark
                else ["#0075af", "#007ca0", "#0f766e"]
            )[idx]
        if st == "warn":
            return "#fbbf24" if dark else "#b45309"
        if st == "fail":
            return "#f87171" if dark else "#dc2626"
        return "#9cb8ce" if dark else "#475569"

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        dark = self.dark
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, QColor("#12253d" if dark else "#e0efff"))
        g.setColorAt(1, QColor("#0c2a32" if dark else "#d8f7f1"))
        p.setPen(QColor("#254259" if dark else "#b9dbed"))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 13, 13)
        p.setPen(QColor(100, 174, 211, 43))
        for x in range(18, w - 10, 18):
            for y in range(15, h - 6, 18):
                p.drawPoint(x, y)
        y = h * 0.41
        c = "#2dd4bf" if dark else "#0f766e"
        warn_c = "#fbbf24" if dark else "#b45309"
        fail_c = "#f87171" if dark else "#dc2626"

        def text(t, x, y, width, sz, color, bold=False, align=Qt.AlignCenter):
            f = QFont("Microsoft YaHei UI")
            f.setPixelSize(sz)
            f.setBold(bold)
            p.setFont(f)
            p.setPen(QColor(color))
            p.drawText(
                QRectF(x, y, width, 24),
                align,
                p.fontMetrics().elidedText(t, Qt.ElideRight, int(width)),
            )

        muted = "#9cb8ce" if dark else "#475569"
        ink = "#f1f5f9" if dark else "#0f172a"
        pill_color = (
            c
            if self.state in ("已验证", "运行中", "正常")
            else fail_c
            if any(k in self.state for k in ("异常", "非规则", "失败"))
            else warn_c
            if "待确认" in self.state
            else muted
        )
        text("当前链路", 22, 12, 120, 14, ink, True, Qt.AlignLeft | Qt.AlignVCenter)
        text(
            "●  " + self.state,
            w - 192,
            12,
            170,
            13,
            pill_color,
            True,
            Qt.AlignRight | Qt.AlignVCenter,
        )
        states = (
            self.node_states
            if len(self.node_states) == 3
            else (["pass"] * 3 if self.state == "已验证" else ["idle"] * 3)
        )
        for i, (name, ico) in enumerate(zip(self.nodes, [6, 1, 7])):
            x = w * (0.16 + i * 0.34)
            a = self._color(states[i], i)
            if i < 2:
                end = x + 0.34 * w
                mid = (x + end) / 2
                seg_st = (
                    "fail"
                    if "fail" in (states[i], states[i + 1])
                    else "pass"
                    if states[i] == "pass" and states[i + 1] == "pass"
                    else "warn"
                    if "warn" in (states[i], states[i + 1])
                    else "idle"
                )
                seg_c = self._color(seg_st, i + 1)
                p.setPen(QPen(QColor(seg_c), 1.6, Qt.DashLine))
                p.drawLine(QPointF(x + 36, y), QPointF(end - 36, y))
                p.setPen(QPen(QColor(seg_c), 2))
                for s in (-1, 1):
                    p.drawLine(QPointF(mid - 3, y + s * 4), QPointF(mid + 2, y))
            halo = QColor(a)
            halo.setAlpha(28)
            p.setPen(Qt.NoPen)
            p.setBrush(halo)
            p.drawEllipse(QPointF(x, y), 33, 33)
            p.setBrush(QColor("#102435" if dark else "#ffffff"))
            p.setPen(QPen(QColor(a), 1.5))
            p.drawEllipse(QPointF(x, y), 25, 25)
            glyph(p, ico, x - 14, y - 14, a, 1.17)
            text(name, x - 90, y + 36, 180, 15, ink, True)
            text(self.details[i], x - w * 0.15, y + 60, w * 0.30, 13, muted)


class Drop(QLabel):
    files = Signal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedHeight(104)
        self.active(False)

    def active(self, on):
        self.setObjectName("hoverDrop" if on else "drop")
        self.setText(
            "松开以添加程序"
            if on
            else "＋   将应用或快捷方式拖到这里\n支持批量添加 .exe 和 .lnk 文件"
        )
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.active(True)

    def dragLeaveEvent(self, e):
        self.active(False)

    def dropEvent(self, e):
        self.active(False)
        e.setDropAction(Qt.CopyAction)
        e.accept()
        self.files.emit(
            [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        )


def sheet(dark):
    (
        bg,
        side,
        face,
        edge,
        ink,
        muted,
        accent,
        hover,
        tint,
        primary,
        on,
        green,
        warn,
        red,
    ) = (
        (
            "#0B1320",
            "#08101C",
            "#111C2E",
            "rgba(148,163,184,0.16)",
            "#F1F5F9",
            "#94A3B8",
            "#2DD4BF",
            "#20334b",
            "#123438",
            "#2DD4BF",
            "#06221f",
            "#34D399",
            "#FBBF24",
            "#F87171",
        )
        if dark
        else (
            "#F4F7FB",
            "#EEF3F9",
            "#FFFFFF",
            "#DCE5F0",
            "#0F172A",
            "#475569",
            "#0F766E",
            "#e3edf6",
            "#d8f5ef",
            "#0F766E",
            "white",
            "#047857",
            "#92400e",
            "#b91c1c",
        )
    )
    return (
        """
    *{font:14px "Microsoft YaHei UI";color:INK}
    QWidget{background:transparent;border:none}
    QMainWindow,QDialog,QMenu,QMessageBox,QAbstractItemView{background:BG}
    #side{background:SIDE;border-right:1px solid EDGE}
    #card,QTableWidget{background:FACE;border:1px solid EDGE;border-radius:12px}
    #title{font-size:25px;font-weight:700} #brand{font-size:19px;font-weight:bold}
    #section{font-size:16px;font-weight:bold} #metric{font-size:23px;font-weight:bold}
    #sub,#hint{color:MUTED;font-size:13px} #hint{padding:4px}
    #badge,#good,#tag,#warn,#error{background:TINT;color:ACCENT;padding:5px 10px;border-radius:6px;font-size:13px;font-weight:600}
    #good{color:GREEN} #warn{color:WARN;background:rgba(224,159,34,0.12)} #error{color:RED;background:rgba(215,60,80,0.12)}
    #tag{background:HOVER;color:MUTED}
    QPushButton,QComboBox,QLineEdit,QPlainTextEdit{background:FACE;border:1px solid EDGE;border-radius:7px;padding:7px 12px;min-height:20px}
    QComboBox,QLineEdit,QPlainTextEdit{background:BG;selection-background-color:#0D9488}
    QComboBox{padding-right:23px} QComboBox::down-arrow{image:none} QComboBox::drop-down{border:0;width:22px}
    QComboBox QAbstractItemView{background:FACE;selection-background-color:TINT;selection-color:ACCENT;padding:5px}
    QPushButton:hover,QComboBox:hover{background:HOVER}
    QPushButton:disabled{color:MUTED}
    QPushButton#primary{background:PRIMARY;color:ONCOLOR;font-weight:bold;border:none;padding:9px 18px}
    QPushButton#primary:hover{background:#0D9488;color:white}
    QPushButton#nav{background:transparent;border:none;text-align:left;padding:0 0 0 48px;height:43px;color:MUTED;font-size:15px}
    QPushButton#nav:hover{background:HOVER}
    QPushButton#nav:checked{color:ACCENT;background:TINT;font-weight:bold}
    QPushButton#link{color:ACCENT;background:transparent;border:none}
    QPushButton#link:hover{background:TINT}
    QPushButton:focus,QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus{border:1px solid ACCENT}
    #drop,#hoverDrop{border:2px dashed #53859b;border-radius:12px;color:ACCENT;background:FACE;font-size:15px}
    #hoverDrop{background:TINT;border-color:ACCENT}
    QHeaderView::section{background:FACE;color:MUTED;text-align:left;border:none;border-bottom:1px solid EDGE;padding:9px;font-size:13px}
    QTableWidget{padding:5px;outline:none;selection-background-color:TINT;selection-color:ACCENT}
    QTableWidget::item{padding:6px;border-bottom:1px solid EDGE}
    QScrollBar:vertical{background:transparent;width:8px;margin:0}
    QScrollBar::handle:vertical{background:#577088;min-height:32px;border-radius:4px}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
    QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent}
    QCheckBox,QListWidget{spacing:8px}
    QCheckBox::indicator,QListWidget::indicator{width:16px;height:16px;border-radius:4px;border:2px solid MUTED;background:FACE}
    QCheckBox::indicator:hover,QListWidget::indicator:hover{border-color:ACCENT}
    QCheckBox::indicator:checked,QListWidget::indicator:checked{border:2px solid PRIMARY;background:PRIMARY}
    """.replace("ONCOLOR", on)
        .replace("PRIMARY", primary)
        .replace("HOVER", hover)
        .replace("ACCENT", accent)
        .replace("TINT", tint)
        .replace("GREEN", green)
        .replace("WARN", warn)
        .replace("RED", red)
        .replace("INK", ink)
        .replace("MUTED", muted)
        .replace("EDGE", edge)
        .replace("FACE", face)
        .replace("SIDE", side)
        .replace("BG", bg)
    )


class Choice(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#7894ad"), 1.6))
        x, y = self.width() - 15, self.height() // 2
        p.drawLine(x - 4, y - 2, x, y + 2)
        p.drawLine(x, y + 2, x + 4, y - 2)

    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()


def monogram(name):
    from PySide6.QtGui import QIcon, QPixmap

    px = QPixmap(64, 64)
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    color = QColor(
        ["#19777d", "#4a5eac", "#8c539a", "#2771a8", "#98613b"][ord(name[0]) % 5]
    )
    p.setBrush(color)
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(1, 1, 62, 62, 15, 15)
    p.setPen(Qt.white)
    p.setFont(QFont("Segoe UI", 23, QFont.Bold))
    p.drawText(px.rect(), Qt.AlignCenter, name[0].upper())
    p.end()
    return QIcon(px)

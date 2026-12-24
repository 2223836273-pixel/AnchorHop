from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHeaderView,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from backend.anchorhop import troubleshoot as doctor

from .design import btn, label, row

STATE_LABELS = {
    "applied": "已执行",
    "restored": "已恢复",
    "pending": "待确认",
}


class HistoryDialog(QDialog):
    """Inspect doctor repair history and trigger single-click rollback."""

    def __init__(self, parent):
        super().__init__(parent)
        self.win = parent
        self.entries = []
        self.setWindowTitle("修复记录与一键回滚")
        self.setMinimumSize(700, 420)
        self.resize(760, 460)

        self.hint = label(
            "所有修复前均已留存加密备份；回滚会校验文件内容与属性，若检测到第三方新修改将自动停止覆盖。",
            "sub",
        )
        self.hint.setWordWrap(True)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["时间（UTC）", "项目", "操作摘要", "状态"])
        self.tbl.verticalHeader().hide()
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl.setShowGrid(False)
        self.tbl.setColumnWidth(0, 175)
        self.tbl.setColumnWidth(1, 130)
        self.tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.tbl.setColumnWidth(3, 86)
        self.tbl.itemSelectionChanged.connect(self._sync_buttons)

        self.rollback_btn = btn("一键回滚所选记录", self._rollback, "primary")
        self.rollback_btn.setEnabled(False)
        self.refresh_btn = btn("刷新列表", self.reload)
        self.close_btn = btn("关闭", self.accept)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(label("修复记录与回滚", "section"))
        layout.addWidget(self.hint)
        layout.addWidget(self.tbl, 1)
        layout.addWidget(
            row(self.refresh_btn, None, self.rollback_btn, self.close_btn, gap=10)
        )

        self.reload()

    def reload(self):
        self.entries = doctor.list_history()
        self.tbl.setRowCount(len(self.entries))
        for i, e in enumerate(self.entries):
            ts = e.timestamp.replace("T", " ")[:19]
            state_txt = STATE_LABELS.get(e.state, e.state)
            for j, val in enumerate([ts, e.item_id, e.summary, state_txt]):
                cell = QTableWidgetItem(val)
                cell.setToolTip(val)
                self.tbl.setItem(i, j, cell)
        self._sync_buttons()

    def _sync_buttons(self):
        idx = self.tbl.currentRow()
        can = 0 <= idx < len(self.entries) and self.entries[idx].state != "restored"
        self.rollback_btn.setEnabled(can and not self.win.demo)

    def _rollback(self):
        idx = self.tbl.currentRow()
        if not (0 <= idx < len(self.entries)):
            return
        entry = self.entries[idx]
        if (
            QMessageBox.question(
                self,
                "确认回滚",
                f"确定将「{entry.summary}」恢复至修改前状态？\n若目标应用正在运行，请先从托盘完全退出。",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            != QMessageBox.Yes
        ):
            return
        self.rollback_btn.setEnabled(False)

        def done(res):
            self.reload()
            if res is not None:
                self.win.tell(f"[{res.status.label}] {res.summary}")

        self.win.job(lambda: doctor.rollback_entry(entry.entry_id), done)

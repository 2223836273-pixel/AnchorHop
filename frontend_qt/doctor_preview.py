from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHeaderView,
    QListWidget,
    QListWidgetItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from backend.anchorhop import troubleshoot as doctor

from .design import btn, card, combo, label, row


class PreviewDialog(QDialog):
    """Preview diffs & options before confirming a single repair plan."""

    def __init__(self, parent, item, action, plan):
        super().__init__(parent)
        self.win = parent
        self.item = item
        self.action = action
        self.plan = plan
        self.confirmed = False
        self.setWindowTitle(f"修复预览 · {item.title}")
        self.setMinimumSize(660, 460)
        is_proc_cleanup = item.item_id == "conflict_procs" and action.key in (
            "cleanup",
            "demo",
        )
        self.is_proc_cleanup = is_proc_cleanup
        self.resize(780, 620 if is_proc_cleanup else 500)

        self.summary = label("", "section")
        self.summary.setWordWrap(True)
        self.notice = label("", "sub")
        self.notice.setWordWrap(True)
        self.admin_badge = label("需要管理员授权（UAC）", "warn")
        self.admin_badge.setVisible(bool(action.requires_admin))

        self.port_combo = None
        self.lock_box = None
        self.proc_list = None
        self.force_box = None
        extra_widgets = []

        if item.item_id == "codex_env" and len(item.candidates) > 1:
            choices = [
                f"{c['port']} · {c['process']}（{', '.join(c.get('sources') or ['监听'])}）"
                for c in item.candidates
            ]
            self.port_combo = combo(choices)
            self.port_combo.currentIndexChanged.connect(self._rebuild)
            extra_widgets.append(
                row(label("目标代理端口", "sub"), (self.port_combo, 1), gap=10)
            )

        if item.item_id == "gemini_flags":
            self.lock_box = QCheckBox(
                "锁定文件为只读，防止下次启动被服务端覆盖（实验性）"
            )
            self.lock_box.setChecked(False)
            self.lock_box.stateChanged.connect(self._rebuild)
            extra_widgets.append(self.lock_box)
            tip = label(
                "提示：此为实验性本地缓存兼容方案。请勿删除备份；应用大版本升级后如问题复现需重新检查开关编号与结构。",
                "sub",
            )
            tip.setWordWrap(True)
            extra_widgets.append(tip)

        if is_proc_cleanup:
            warn_lbl = label(
                "不可撤销提醒：结束进程或停止服务无法通过回滚恢复运行态，未保存数据可能丢失；"
                "后台服务仅作本次临时停止，不修改开机自启，不卸载。",
                "warn",
            )
            warn_lbl.setWordWrap(True)
            extra_widgets.append(warn_lbl)

            self.proc_list = QListWidget()
            self.proc_list.setMaximumHeight(115)
            for cand in item.candidates:
                pid_part = f" (PID {cand['pid']})" if cand.get("pid") else ""
                text = (
                    f"[{cand['tag']}] {cand['name']}{pid_part} · "
                    f"{cand['family']} · {cand['evidence']}"
                )
                li = QListWidgetItem(text)
                li.setFlags(li.flags() | Qt.ItemIsUserCheckable)
                li.setCheckState(Qt.Unchecked)
                li.setData(Qt.UserRole, cand["key"])
                self.proc_list.addItem(li)
            self.proc_list.itemChanged.connect(self._rebuild)
            extra_widgets.append(label("请勾选要清理的目标（默认全不勾选，已排除系统核心与当前 FlClash）：", "sub"))
            extra_widgets.append(self.proc_list)

            self.force_box = QCheckBox(
                "优雅关闭超时（4 秒）后强制结束（托盘/无窗口后台进程通常需勾选此项）"
            )
            self.force_box.setChecked(False)
            self.force_box.toggled.connect(self._rebuild)
            extra_widgets.append(self.force_box)

        self.diff_table = QTableWidget(0, 4)
        self.diff_table.setMinimumHeight(110)
        self.diff_table.setHorizontalHeaderLabels(["文件 / 目标", "行号", "原值", "改为"])
        self.diff_table.verticalHeader().hide()
        self.diff_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.diff_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.diff_table.setShowGrid(False)
        self.diff_table.setColumnWidth(0, 190)
        self.diff_table.setColumnWidth(1, 58)
        self.diff_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.diff_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)

        self.confirm_btn = btn("确认执行修复", self._accept, "primary")
        self.cancel_btn = btn("取消", self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        layout.addWidget(
            row(
                label(f"{item.title} · {action.title}", "section"),
                None,
                self.admin_badge,
            )
        )
        layout.addWidget(card(self.summary, self.notice, *extra_widgets, gap=8))
        detail_title = (
            "即将清理的已勾选目标（操作不可撤销，执行记录写入脱敏日志）"
            if is_proc_cleanup
            else "即将执行的变更明细（修改前自动加密备份，支持一键回滚）"
        )
        layout.addWidget(label(detail_title, "sub"))
        layout.addWidget(self.diff_table, 1)
        layout.addWidget(row(None, self.cancel_btn, self.confirm_btn, gap=10))

        self._render_plan(plan)

    def current_options(self):
        opts = {"action": self.action.key}
        if self.port_combo is not None:
            idx = self.port_combo.currentIndex()
            if 0 <= idx < len(self.item.candidates):
                opts["port"] = self.item.candidates[idx]["port"]
        if self.lock_box is not None:
            opts["lock_readonly"] = self.lock_box.isChecked()
        if self.proc_list is not None:
            selected = []
            for i in range(self.proc_list.count()):
                li = self.proc_list.item(i)
                if li.checkState() == Qt.Checked:
                    selected.append(li.data(Qt.UserRole))
            opts["selected"] = selected
            opts["allow_force"] = bool(self.force_box and self.force_box.isChecked())
        return opts

    def _rebuild(self, *_):
        new_plan = doctor.build_plan(self.item.item_id, self.current_options())
        self.plan = new_plan
        self._render_plan(new_plan)

    def _render_plan(self, plan):
        self.summary.setText(plan.summary or "暂无变更说明")
        has_token = bool(plan.token)
        needs_admin = bool(
            self.action.requires_admin
            or any(getattr(a, "requires_admin", False) for a in (plan.actions or ()))
        )
        self.admin_badge.setVisible(needs_admin)
        if not has_token:
            if self.is_proc_cleanup and not self.win.demo:
                self.notice.setText("请先在上方清单中勾选至少一项要清理的目标，确认按钮才会启用。")
            else:
                self.notice.setText(
                    "当前处于演示模式或暂不满足安全写入条件，仅展示预览，确认按钮已禁用。"
                )
        elif needs_admin:
            self.notice.setText(
                "确认后将弹出 Windows 管理员授权（UAC）提示；取消授权不会改动系统。"
            )
        elif self.is_proc_cleanup:
            self.notice.setText(
                "执行前将按 PID + 启动时间 + 可执行路径二次校验，防止误杀复用 PID 的其他进程。"
            )
        else:
            self.notice.setText(
                "确认前请核对下方差异；备份失败或文件已被其他程序改动时会自动中止。"
            )
        self.confirm_btn.setEnabled(has_token)

        diffs = list(plan.diffs or ())
        self.diff_table.setRowCount(len(diffs))
        any_line = any(d.line for d in diffs)
        self.diff_table.setColumnHidden(1, not any_line)
        for i, d in enumerate(diffs):
            for j, val in enumerate(
                [d.file, str(d.line) if d.line else "—", d.old, d.new]
            ):
                cell = QTableWidgetItem(val)
                cell.setToolTip(val)
                self.diff_table.setItem(i, j, cell)

    def _accept(self):
        if not self.plan.token:
            return
        self.confirmed = True
        self.accept()

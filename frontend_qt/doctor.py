from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QScrollArea

from backend.anchorhop import troubleshoot as doctor
from backend.anchorhop.troubleshoot import privacy, watcher
from backend.anchorhop.troubleshoot.models import Status
from backend.anchorhop.troubleshoot.profiles import codex_env

from .design import box, btn, card, label, row
from .doctor_history import HistoryDialog
from .doctor_preview import PreviewDialog

STATUS_ROLE = {
    Status.OK: "good",
    Status.ERROR: "error",
    Status.WARN: "warn",
    Status.AUTH_REQUIRED: "warn",
    Status.UNVERIFIED: "badge",
    Status.NA: "tag",
}


class Doctor:
    """Network Doctor mixin for Window."""

    def doctor_page(self):
        self.doctor_report = None
        self.doctor_summary = label("点击右上角「开始全面诊断」，只读体检本地代理、纯 TUN 路由与应用兼容状态。", "sub")
        self.doctor_summary.setWordWrap(True)
        self.doctor_counts = label("尚未诊断", "tag")

        self.doctor_list = box(gap=10)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(self.doctor_list)

        self.doctor_run_btn = btn("开始全面诊断", self.run_doctor_diag, "primary")
        self.doctor_hist_btn = btn("修复记录与回滚", self.open_doctor_history)
        self.doctor_watch_btn = btn("开启抖动抓现行监测", self._toggle_doctor_watcher)
        self.doctor_copy_btn = btn("复制脱敏急救报告", self.copy_doctor_report)
        self.doctor_log_btn = btn("展开操作日志", self._toggle_doctor_log)

        self.doctor_watcher = None
        self._doctor_watch_seen = 0
        self._doctor_watch_timer = QTimer(self)
        self._doctor_watch_timer.setInterval(1500)
        self._doctor_watch_timer.timeout.connect(self._poll_doctor_watcher)

        self.doctor_watch_lbl = label("", "sub")
        self.doctor_watch_lbl.setWordWrap(True)
        self.doctor_watch_lbl.setVisible(False)

        self.doctor_log = QPlainTextEdit()
        self.doctor_log.setReadOnly(True)
        self.doctor_log.setMaximumHeight(120)
        self.doctor_log.setVisible(False)
        self.doctor_log.setPlaceholderText("此处记录每次诊断、修复与回滚的关键步骤（自动脱敏）。")

        header_card = card(
            row(
                label("网络环境总览", "section"),
                self.doctor_counts,
                None,
                self.doctor_run_btn,
            ),
            self.doctor_summary,
            self.doctor_watch_lbl,
            gap=8,
        )

        self._render_doctor_placeholder()
        return box(
            header_card,
            (area, 1),
            self.doctor_log,
            row(
                self.doctor_hist_btn,
                self.doctor_watch_btn,
                self.doctor_log_btn,
                None,
                self.doctor_copy_btn,
            ),
            gap=12,
        )

    def _toggle_doctor_watcher(self):
        if self.doctor_watcher and self.doctor_watcher.running:
            self._stop_doctor_watcher()
            self._doctor_append_log("已停止抖动抓现行监测（只读）。")
            return
        self._doctor_watch_seen = 0
        self.doctor_watcher = watcher.JitterWatcher(demo=self.demo)
        self.doctor_watcher.start()
        self._doctor_watch_timer.start()
        self.doctor_watch_btn.setText("停止抓现行监测")
        self.doctor_watch_lbl.setText(
            "抓现行监测运行中（纯只读 · 常态 60s / 异常自动 15s 连拍 5 分钟，不改配置）…"
        )
        self.doctor_watch_lbl.setVisible(True)
        self._doctor_append_log("已开启抖动抓现行监测（纯只读，记录至 doctor-backups/net-watch.jsonl）。")

    def _poll_doctor_watcher(self):
        w = self.doctor_watcher
        if not w:
            return
        if w.samples_count <= self._doctor_watch_seen or not w.last_sample:
            return
        self._doctor_watch_seen = w.samples_count
        s = w.last_sample
        self.doctor_watch_lbl.setText(
            f"抓现行监测中（只读）：已采 {w.samples_count} 次 · 异常 {w.anomaly_count} 次 · "
            f"最近判定「{s.get('verdict')}」· 7890 {s.get('proxy_7890_ms')}ms / TUN {s.get('tun_ms')}ms / "
            f"节点存活 {s.get('nodes_alive')}/{s.get('nodes_total')}"
        )
        if s.get("anomaly"):
            self._doctor_append_log(
                f"[抓现行异常] {s.get('verdict')} · CN={s.get('cn_ok')} 7890={s.get('proxy_7890_ok')} "
                f"TUN={s.get('tun_ok')} 节点={s.get('nodes_alive')}/{s.get('nodes_total')} "
                f"TW={s.get('time_wait')} 事件={s.get('sys_events')}"
            )

    def _stop_doctor_watcher(self):
        if hasattr(self, "_doctor_watch_timer"):
            self._doctor_watch_timer.stop()
        if getattr(self, "doctor_watcher", None):
            self.doctor_watcher.stop()
        if hasattr(self, "doctor_watch_btn"):
            self.doctor_watch_btn.setText("开启抖动抓现行监测")
        if hasattr(self, "doctor_watch_lbl") and self.doctor_watch_lbl.isVisible():
            w = self.doctor_watcher
            if w and w.samples_count:
                self.doctor_watch_lbl.setText(
                    f"抓现行监测已停止：累计采样 {w.samples_count} 次 · 异常 {w.anomaly_count} 次（脱敏日志保存在 doctor-backups/net-watch.jsonl）"
                )

    def _doctor_append_log(self, line):
        if hasattr(self, "doctor_log"):
            self.doctor_log.appendPlainText(privacy.redact(line))

    def _toggle_doctor_log(self):
        vis = not self.doctor_log.isVisible()
        self.doctor_log.setVisible(vis)
        self.doctor_log_btn.setText("收起操作日志" if vis else "展开操作日志")

    def _clear_doctor_list(self):
        lay = self.doctor_list.layout()
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _render_doctor_placeholder(self):
        self._clear_doctor_list()
        lay = self.doctor_list.layout()
        items = [
            ("01", "纯 TUN 网络", "检查 FlClash 虚拟网卡、Fake-IP 路由覆盖、死隧道、端口耗尽告警与三路连通性"),
            ("02", "失效 / 残留本机系统代理", "检测关闭后残留的 ProxyServer 或无人监听死端口，安全清理并支持回滚"),
            ("03", "Codex 应用代理", "自动探测本机真实代理端口，核对 ~/.codex/.env 是否端口失配"),
            ("04", "Gemini 原生代理解析（实验性）", "检查本机开关缓存 45927467 状态，支持安全开启与还原"),
            ("05", "Microsoft Store 与系统代理", "检查纯 TUN 与系统代理双开、UWP 回环豁免与冲突服务"),
            ("06", "冲突网络进程与服务清理", "只扫代理 / VPN / 加速器家族残留与共存项，支持勾选清理或可逆停用自启服务/任务"),
            ("07", "代理稳定性与链路校准", "核查链式前置自动容灾、代理域名国内 DNS 与 TUN MTU（支持配合底部抓现行监测）"),
            ("08", "Windows TCP 动态端口池", "检测动态端口范围与 4227/4266 耗尽告警，支持经 UAC 扩充至 50,000 并回滚"),
            ("09", "后台长连接与节能环境", "核查接电自动睡眠、物理网卡节能省电与 Muse 后台运行权限（附客户端内设置提醒）"),
        ]
        for num, title, desc in items:
            d_lbl = label(desc, "sub")
            d_lbl.setWordWrap(True)
            lay.addWidget(
                card(
                    row(
                        label(num, "badge"),
                        label(title, "section"),
                        None,
                        label("未检测", "tag"),
                    ),
                    d_lbl,
                    gap=6,
                )
            )
        lay.addStretch()

    def run_doctor_diag(self):
        self._doctor_append_log("开始只读全面诊断…")
        self.doctor_counts.setText("诊断中…")
        self.doctor_counts.setObjectName("badge")
        self.doctor_counts.style().unpolish(self.doctor_counts)
        self.doctor_counts.style().polish(self.doctor_counts)

        def done(report):
            if report is None:
                return
            self.doctor_report = report
            self.render_doctor_report()
            self._doctor_append_log(
                "全面诊断完成："
                + " / ".join(f"{i.title}={i.status.label}" for i in report.items)
            )

        self.job(lambda: doctor.run_diagnosis(demo=self.demo), done)

    def render_doctor_report(self):
        report = getattr(self, "doctor_report", None)
        if not report:
            return
        private = self.private.isChecked()
        self._clear_doctor_list()
        lay = self.doctor_list.layout()

        n_err = sum(i.status == Status.ERROR for i in report.items)
        n_warn = sum(
            i.status in (Status.WARN, Status.AUTH_REQUIRED) for i in report.items
        )
        n_ok = sum(i.status == Status.OK for i in report.items)
        if n_err:
            badge_txt, badge_role = f"发现 {n_err} 项异常", "error"
        elif n_warn:
            badge_txt, badge_role = f"有 {n_warn} 项待确认", "warn"
        else:
            badge_txt, badge_role = f"{n_ok} 项正常", "good"
        self.doctor_counts.setText(badge_txt)
        self.doctor_counts.setObjectName(badge_role)
        self.doctor_counts.style().unpolish(self.doctor_counts)
        self.doctor_counts.style().polish(self.doctor_counts)
        self.doctor_summary.setText(
            "演示模式（纯虚构数据，不读写本机文件或网络配置）"
            if report.demo
            else "全面只读诊断已完成。请先展开证据核对，再按需分项点击修复按钮预览差异。"
        )

        for idx, item in enumerate(report.items, 1):
            st_lbl = label(item.status.label, STATUS_ROLE.get(item.status, "tag"))
            sum_text = privacy.redact(item.summary) if private else item.summary
            sum_lbl = label(sum_text, "sub")
            sum_lbl.setWordWrap(True)

            ev_box = box(gap=4)
            for ev in item.evidence:
                val = privacy.redact(ev.value) if private else ev.value
                line = label(f"{ev.label}：{val}", "sub")
                line.setWordWrap(True)
                ev_box.layout().addWidget(line)
            if not item.evidence:
                ev_box.layout().addWidget(label("暂无额外技术证据。", "sub"))
            ev_box.setVisible(False)

            ev_btn = btn("查看证据", lambda b=ev_box: None, "link")

            def toggle_ev(box_w=ev_box, b_w=ev_btn):
                v = not box_w.isVisible()
                box_w.setVisible(v)
                b_w.setText("收起证据" if v else "查看证据")

            ev_btn.clicked.disconnect()
            ev_btn.clicked.connect(toggle_ev)

            act_widgets = [ev_btn, None]
            if item.item_id == "codex_env" and not report.demo:
                act_widgets.append(
                    btn(
                        "重新打开 Codex",
                        self._restart_codex_explicit,
                    )
                )
            for act in item.actions:
                title = act.title + ("（需 UAC）" if act.requires_admin else "")
                role = (
                    "primary"
                    if item.status == Status.ERROR and not act.requires_admin
                    else ""
                )
                act_widgets.append(
                    btn(
                        title,
                        lambda it=item, ac=act: self._open_doctor_preview(it, ac),
                        role,
                    )
                )

            lay.addWidget(
                card(
                    row(
                        label(f"{idx:02d}", "badge"),
                        label(item.title, "section"),
                        None,
                        st_lbl,
                    ),
                    sum_lbl,
                    ev_box,
                    row(*act_widgets, gap=8),
                    gap=8,
                )
            )
        lay.addStretch()

    def _open_doctor_preview(self, item, action):
        opts = {"action": action.key}
        if item.item_id == "codex_env" and item.candidates:
            opts["port"] = item.candidates[0]["port"]
        if item.item_id == "gemini_flags":
            opts["lock_readonly"] = False
        if item.item_id == "conflict_procs" and action.key == "cleanup":
            opts["selected"] = []
            opts["allow_force"] = False
        plan = doctor.build_plan(item.item_id, opts)
        dlg = PreviewDialog(self, item, action, plan)
        if dlg.exec() and dlg.confirmed and dlg.plan.token:
            chosen_plan = dlg.plan
            chosen_opts = dlg.current_options()
            self._doctor_append_log(
                f"用户确认执行：{item.title} / {action.title}（{chosen_plan.summary}）"
            )

            def done(res):
                if res is None:
                    return
                self._doctor_append_log(
                    f"执行结果：[{res.status.label}] {res.summary}"
                    + (f"（记录 {res.entry_id[:16]}）" if res.entry_id else "")
                )
                for ev in res.evidence or ():
                    self._doctor_append_log(f"  · {ev.label}：{ev.value}")
                if res.status in (Status.WARN, Status.ERROR) and not self.doctor_log.isVisible():
                    self._toggle_doctor_log()
                timed_out = [
                    ev.value
                    for ev in (res.evidence or ())
                    if "优雅关闭超时" in str(ev.value)
                ]
                if (
                    item.item_id == "conflict_procs"
                    and action.key == "cleanup"
                    and timed_out
                    and not chosen_opts.get("allow_force")
                    and chosen_opts.get("selected")
                ):
                    if self.yes(
                        "以下目标藏在托盘或后台无主窗口，未响应普通关闭（已按安全规则暂未强杀）：\n\n"
                        + "\n".join("· " + x for x in timed_out)
                        + "\n\n是否现在直接强制结束这些已勾选进程？（操作不可撤销）"
                    ):
                        force_plan = doctor.build_plan(
                            item.item_id,
                            dict(chosen_opts, allow_force=True),
                        )
                        if force_plan.token:
                            self._doctor_append_log("用户二次确认强制结束超时进程…")

                            def force_done(fres):
                                if fres is None:
                                    return
                                self._doctor_append_log(
                                    f"强制结束结果：[{fres.status.label}] {fres.summary}"
                                )
                                for fev in fres.evidence or ():
                                    self._doctor_append_log(
                                        f"  · {fev.label}：{fev.value}"
                                    )
                                self.tell(f"[{fres.status.label}] {fres.summary}")
                                self.run_doctor_diag()

                            self.job(
                                lambda: doctor.apply_plan(force_plan, confirm=True),
                                force_done,
                            )
                            return
                self.tell(f"[{res.status.label}] {res.summary}")
                self.run_doctor_diag()

            self.job(lambda: doctor.apply_plan(chosen_plan, confirm=True), done)

    def _restart_codex_explicit(self):
        if not self.yes(
            "请先确认你已从系统托盘完全退出 Codex（AnchorHop 不会强杀进程）。\n现在尝试重新打开 Codex 吗？"
        ):
            return
        self._doctor_append_log("用户主动触发重新打开 Codex…")

        def run():
            codex_env.restart(confirm=True)
            return "已请求重新打开 Codex，请观察联网状态。"

        self.job(run, self.tell)

    def open_doctor_history(self):
        dlg = HistoryDialog(self)
        dlg.exec()
        if self.doctor_report is not None and not self.demo:
            self.run_doctor_diag()

    def copy_doctor_report(self):
        if not self.doctor_report:
            return self.tell("请先点击「开始全面诊断」。")
        text = (
            "AnchorHop 1.6.1 · 网络急救报告"
            + (" (DEMO)" if self.demo else "")
            + "\n"
            + doctor.export_report(self.doctor_report)
        )
        if self.yes(text + "\n\n以上内容已自动脱敏，确认复制到剪贴板？"):
            QApplication.clipboard().setText(text)
            self._doctor_append_log("已复制脱敏急救报告。")

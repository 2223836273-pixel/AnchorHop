import json
from pathlib import Path

from PySide6.QtCore import QStringListModel, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QFileDialog, QListView

from backend.anchorhop import control, core, lan, live, qr, rules, sources

from .design import box, btn, card, combo, field, label, row

KINDS = ["original", "standalone", "combined"]
TITLES = ["原始订阅", "独立静态出口", "链式组合"]
MODES = ["none", "tail", "full"]
CHANNELS = ["auto", "system", "direct", "flclash"]
SCENE_LABELS = ["链式静态", "普通订阅", "直连", "独立静态", "拦截", "不单独指定"]


class Picker(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("选择首选节点")
        self.resize(600, 510)
        self.search = field(hint="搜索节点名称、地区、Emoji 或倍率")
        self.view = QListView()
        self.view.setUniformItemSizes(True)
        self.model = QStringListModel(self)
        self.view.setModel(self.model)
        self.check = QCheckBox("显示已过滤节点与原因")
        self.items = parent.usable
        self.skipped = parent.skipped
        self.search.textChanged.connect(self.update_list)
        self.check.toggled.connect(self.update_list)
        self.view.doubleClicked.connect(self.pick)
        self.view.setStyleSheet(
            "QListView::item{padding:8px} QListView::item:selected{background:#0D9488;color:white}"
        )
        content = box(
            row(
                label("首选中转", "title"),
                None,
                label(f"{len(self.items)} 个可用节点", "badge"),
            ),
            self.search,
            self.view,
            self.check,
            row(None, btn("取消", self.reject), btn("确认选择", self.pick, "primary")),
            pad=20,
        )
        self.setLayout(content.layout())
        self.update_list()

    def update_list(self, *_):
        q = self.search.text().casefold()
        self.visible = [("自动故障切换", 0, ""), ("延迟优选", 1, "")] + [
            (v["name"], 2, v["name"]) for v in self.items if q in v["name"].casefold()
        ]
        if self.check.isChecked():
            self.visible.extend(
                (f"已过滤  ·  {n}  /  {reason}", -1, "")
                for n, reason in self.skipped
                if q in n.casefold()
            )
        self.model.setStringList([v[0] for v in self.visible])
        self.view.setCurrentIndex(self.model.index(0))

    def pick(self, *_):
        i = self.view.currentIndex().row()
        if i >= 0 and self.visible[i][1] >= 0:
            self.choice = self.visible[i]
            self.accept()


class QrDialog(QDialog):
    def __init__(self, parent, body_text, title, userinfo="", demo=False):
        super().__init__(parent)
        self.setWindowTitle("手机局域网扫码导入")
        self.resize(540, 668)
        self.demo = demo
        self.body_text = body_text
        self.profile_title = title or "AnchorHop"
        self.userinfo = userinfo
        self.share = None
        self.candidates = (
            [("演示局域网", "192.0.2.10")] if demo else lan.lan_candidates()
        )
        if not self.candidates:
            raise rules.Problem(
                "未检测到可用的局域网 IPv4 网卡，请确认电脑已连入路由器 Wi-Fi 或以太网。"
            )
        self.nic = combo([f"{n}  ·  {ip}" for n, ip in self.candidates])
        self.mode = combo(
            [
                "通用链接（推荐 · FlClash / Clash Mi / Stash App 内扫码）",
                "FlClash 深链（手机系统相机直唤 FlClash）",
            ]
        )
        self.fw_lbl = label("正在检测 Windows 防火墙状态…", "sub")
        self.fw_lbl.setWordWrap(True)
        self.fw_btn = btn("一键放行防火墙", self.enable_firewall)
        self.qr_view = label()
        self.qr_view.setAlignment(Qt.AlignCenter)
        self.qr_view.setMinimumSize(264, 264)
        self.qr_view.setStyleSheet(
            "background:#FFFFFF;border-radius:14px;padding:10px;"
        )
        self.status_lbl = label("准备中…", "badge")
        self.status_lbl.setWordWrap(True)
        self.hint_lbl = label(
            "1. 扫码前请先关闭手机代理，并确认手机 Wi-Fi 与电脑处于同一局域网网段；\n"
            "2. 仅经本机局域网直传，不经过微信或云端，90 秒后自动关闭。",
            "sub",
        )
        self.hint_lbl.setWordWrap(True)
        self.copy_btn = btn("复制链接", self.copy_url)
        self.regen_btn = btn("重新生成", self.restart_share)
        content = box(
            row(
                label("扫码导入手机", "title"),
                None,
                label(self.profile_title[:18], "badge"),
            ),
            row(label("局域网网卡", "sub"), (self.nic, 1)),
            row(label("二维码格式", "sub"), (self.mode, 1)),
            row((self.fw_lbl, 1), self.fw_btn, gap=8),
            row(None, self.qr_view, None),
            self.status_lbl,
            self.hint_lbl,
            row(
                self.copy_btn,
                self.regen_btn,
                None,
                btn("停止并关闭", self.reject, "primary"),
            ),
            pad=20,
            gap=9,
        )
        self.setLayout(content.layout())
        self.nic.currentIndexChanged.connect(self.restart_share)
        self.mode.currentIndexChanged.connect(self.render_qr)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.refresh_firewall()
        self.restart_share()

    def refresh_firewall(self):
        if self.demo:
            self.fw_lbl.setText("Windows 防火墙已放行同局域网入站（演示）")
            self.fw_lbl.setObjectName("good")
            self.fw_lbl.style().unpolish(self.fw_lbl)
            self.fw_lbl.style().polish(self.fw_lbl)
            self.fw_btn.setText("重新放行防火墙")
            return
        allowed, msg = lan.firewall_status()
        self.fw_lbl.setText(msg)
        self.fw_lbl.setObjectName("good" if allowed else "warn")
        self.fw_lbl.style().unpolish(self.fw_lbl)
        self.fw_lbl.style().polish(self.fw_lbl)
        self.fw_btn.setText("重新放行防火墙" if allowed else "一键放行防火墙")
        self.fw_btn.setObjectName("" if allowed else "primary")
        self.fw_btn.style().unpolish(self.fw_btn)
        self.fw_btn.style().polish(self.fw_btn)

    def enable_firewall(self):
        if self.demo:
            return
        parent = self.parent()
        if hasattr(parent, "yes") and not parent.yes(
            "将请求 Windows 管理员权限，仅放行当前 AnchorHop 程序的同局域网（LocalSubnet）TCP 入站连接，绝不开放公网。继续吗？"
        ):
            return
        try:
            msg = lan.allow_firewall()
            self.refresh_firewall()
            self.status_lbl.setText(msg + "，现在可直接用手机扫码。")
        except rules.Problem as exc:
            if hasattr(parent, "tell"):
                parent.tell(str(exc))
            else:
                self.status_lbl.setText(str(exc))

    def current_payload_url(self):
        if self.demo:
            base = "http://192.0.2.10:54321/demo-token/AnchorHop.yaml"
            return (
                base
                if self.mode.currentIndex() == 0
                else "flclash://install-config?url=" + base + "&name=AnchorHop"
            )
        if not self.share:
            return ""
        return self.share.url if self.mode.currentIndex() == 0 else self.share.deeplink

    def render_qr(self, *_):
        text = self.current_payload_url()
        if not text:
            return
        png = qr.render_png(text, scale=6, border=4)
        pic = QPixmap()
        pic.loadFromData(png)
        self.qr_view.setPixmap(
            pic.scaled(252, 252, Qt.KeepAspectRatio, Qt.FastTransformation)
        )

    def restart_share(self, *_):
        self.stop_share()
        if self.demo:
            self.render_qr()
            self.status_lbl.setText("演示模式 · 未开启局域网监听（仅供界面预览）")
            return
        _, ip = self.candidates[self.nic.currentIndex()]
        try:
            self.share = lan.LanShare(
                self.body_text,
                self.profile_title,
                ip,
                timeout=90,
                userinfo=self.userinfo,
                allowed_ips=[x[1] for x in self.candidates],
            )
        except rules.Problem as exc:
            self.status_lbl.setText(str(exc))
            return
        self.render_qr()
        self.timer.start(500)
        self.tick()

    def tick(self):
        if not self.share:
            return
        if self.share.done.is_set():
            self.timer.stop()
            peer = self.share.fetched_by or "手机设备"
            self.status_lbl.setText(
                f"手机已成功拉取配置（{peer} · 共 {self.share.fetch_count} 次），局域网通道已自动关闭。"
            )
            self.status_lbl.setObjectName("good")
            self.status_lbl.style().unpolish(self.status_lbl)
            self.status_lbl.style().polish(self.status_lbl)
            return
        rem = self.share.remaining()
        if rem <= 0 or self.share.stopped.is_set():
            self.timer.stop()
            self.status_lbl.setText("已超时自动关闭，如需再次扫码请点「重新生成」。")
            self.status_lbl.setObjectName("warn")
            self.status_lbl.style().unpolish(self.status_lbl)
            self.status_lbl.style().polish(self.status_lbl)
            return
        if self.share.fetch_count > 0:
            peer = self.share.fetched_by or "手机设备"
            self.status_lbl.setObjectName("good")
            self.status_lbl.style().unpolish(self.status_lbl)
            self.status_lbl.style().polish(self.status_lbl)
            self.status_lbl.setText(
                f"已收到手机拉取（{peer} · 第 {self.share.fetch_count} 次），剩余 {rem} 秒，导入完成后可点「停止并关闭」。"
            )
            return
        self.status_lbl.setObjectName("badge")
        self.status_lbl.style().unpolish(self.status_lbl)
        self.status_lbl.style().polish(self.status_lbl)
        self.status_lbl.setText(
            f"剩余 {rem} 秒 · 等待手机连入（尚未收到请求，请关掉手机代理后扫码）…"
        )

    def copy_url(self):
        text = self.current_payload_url()
        if text:
            QApplication.clipboard().setText(text)
            self.status_lbl.setText("已复制一次性局域网链接（90 秒或单次读取后失效）。")

    def stop_share(self):
        if hasattr(self, "timer") and self.timer.isActive():
            self.timer.stop()
        if self.share:
            self.share.stop()
            self.share = None

    def closeEvent(self, event):
        self.stop_share()
        super().closeEvent(event)

    def reject(self):
        self.stop_share()
        super().reject()


def demo():
    return {
        "proxies": [
            dict(name=n, type="socks5", server="192.0.2.2", port=1080)
            for n in [
                "Aurora 01 · 1x",
                "Aurora 02 · 1x",
                "Harbor 01 · 2x",
                "Lake 01 · 1x",
                "Lake 02 · 1x",
                "Orbit 01 · 2x",
                "Orbit 02 · 1x",
                "剩余流量提示",
            ]
        ],
        "rules": ["MATCH,DIRECT"],
    }


class Center:
    def center(self):
        from .window import scroll

        self.source = combo(
            ["FlClash 已有订阅（推荐）", "本地 YAML 文件", "HTTPS 订阅链接"]
        )
        self.channel = combo(["自动选择", "系统网络", "直连", "当前 FlClash 本机代理"])
        self.local = combo([])
        self.src_data = None
        self.sub_userinfo = None
        self.usable = []
        self.skipped = []
        self.stamp = ""
        self.summary = label("选择来源，读取节点后可离线生成快照", "sub")
        self.summary.setWordWrap(True)
        self.main_name = field()
        self.main_name.setText("出口开关")
        self.sub_name = field(
            hint="留空则与「订阅节点」合并，FlClash 仅显示 2 个选项卡（推荐）"
        )
        self.sub_name.setText("")
        self.display = combo(["不显示 IP", "仅显示尾号", "显示完整 IP"])
        self.display.setCurrentIndex(1)
        self.preview = label("", "badge")
        self.choose_btn = btn("选择首选节点", self.choose)
        self.selected = label("自动故障切换", "badge")
        self.files = btn("选择文件", self.read_source)
        self.source.currentIndexChanged.connect(self.source_changed)
        self.local.currentIndexChanged.connect(self.reset_source)
        self.account[0].textChanged.connect(self.reset_source)
        for w in (
            self.filters,
            self.name_fields["static"],
            self.name_fields["auto"],
            self.name_fields["relay"],
            self.main_name,
            self.sub_name,
            self.account[1],
        ):
            w.textChanged.connect(self.summarize)
        self.display.currentIndexChanged.connect(self.summarize)
        self.retry = btn("通过 FlClash 重试", lambda: self.fetch("flclash"), "link")
        self.retry.hide()
        one = card(
            row(
                label("01   订阅来源", "section"),
                None,
                self.retry,
                btn("查看过滤原因", self.reasons, "link"),
            ),
            row(
                self.source,
                (self.local, 1),
                self.files,
                (self.account[0], 1),
                self.channel,
                btn("读取 / 刷新节点", self.read_source),
            ),
            self.summary,
            gap=8,
        )
        two = card(
            row(label("02   固定出口", "section"), self.protocol, None, self.preview),
            row(
                (self.name_fields["static"], 1),
                self.display,
                btn("读取旧配置", lambda: self.real(self.load_yaml), "link"),
            ),
            self.paste,
            row(
                *[
                    (box(label(t, "sub"), v, gap=3), 1)
                    for t, v in zip(
                        ["IPv4 地址", "端口", "账号", "密码"], self.account[1:]
                    )
                ]
            ),
            gap=8,
        )
        self.checks = []
        self.titles = []
        cards = []
        for i, t in enumerate(TITLES):
            caption = (
                "02  独立静态（无中转）" if i == 1 else f"0{i + 1}  " + t
            )
            c = QCheckBox(caption)
            if i == 1:
                c.setToolTip("不经过订阅中转，直连静态出口（需当前网络直连可达）")
            c.setChecked(True)
            self.checks.append(c)
            name = field() if i < 2 else self.name_fields["profile"]
            name.setText(t)
            self.titles.append(name)
            cards.append((box(c, name, gap=6), 1))
        self.scene_combos = {}
        init_cfg = self.load_scene_config()
        init_scenes = init_cfg["scenes"]
        self.rule_mode = combo(
            [
                "简单模式（推荐 · 100% 听从出口开关）",
                "高级场景分流（GEOSITE 社区规则）",
            ]
        )
        self.rule_mode.setCurrentIndex(1 if init_cfg["enable_scenes"] else 0)
        scene_rows = []
        items = list(rules.SCENES)
        for i in range(0, len(items), 2):
            pair = []
            for key, title, _, _ in items[i : i + 2]:
                c = combo(SCENE_LABELS)
                c.setCurrentIndex(rules.SCENE_POLICIES.index(init_scenes[key]))
                c.currentIndexChanged.connect(self.save_scenes)
                self.scene_combos[key] = c
                pair.append((row(label(title, "sub"), None, c, gap=8), 1))
            if len(pair) == 1:
                pair.append((box(), 1))
            scene_rows.append(row(*pair, gap=16))
        self.scenes_panel = box(
            *scene_rows,
            label(
                "注意：高级模式下，已指定的 GEOSITE 场景规则会优先于「出口开关」；广告拦截默认关闭。",
                "sub",
            ),
            gap=7,
        )
        self.simple_hint = label(
            "仅保留个人应用/域名分流 + 国内/局域网直连 + 出口开关，无隐藏场景抢跑，最稳易排查。",
            "sub",
        )
        self.simple_hint.setWordWrap(True)
        self.reset_scenes_btn = btn("恢复默认场景", self.reset_scenes, "link")

        def toggle_rule_mode(*_):
            adv = self.rule_mode.currentIndex() == 1
            self.scenes_panel.setVisible(adv)
            self.reset_scenes_btn.setVisible(adv)
            self.simple_hint.setVisible(not adv)
            self.save_scenes()

        self.rule_mode.currentIndexChanged.connect(toggle_rule_mode)
        scenes_card = card(
            row(
                label("03   分流模式", "section"),
                (self.rule_mode, 1),
                self.reset_scenes_btn,
            ),
            self.simple_hint,
            self.scenes_panel,
            gap=7,
        )
        self.quic_opt = QCheckBox(
            "拦截 UDP 443（遇 Cloudflare / HTTP3 站点卡顿时再启用，默认关闭）"
        )
        self.quic_opt.setChecked(init_cfg["quic_reject"])
        self.quic_opt.toggled.connect(self.save_scenes)
        toggle_rule_mode()
        advanced = box(
            *[
                row(label(t, "sub"), (w, 1))
                for t, w in [
                    ("出口开关组", self.main_name),
                    ("节点选择组", self.name_fields["relay"]),
                    ("独立原订阅组（选填）", self.sub_name),
                    ("后台自动组（隐藏）", self.name_fields["auto"]),
                    ("订阅池别名", self.name_fields["provider"]),
                    ("排除关键词", self.filters),
                ]
            ],
            self.quic_opt,
        )
        advanced.hide()
        guide = label(
            "FlClash 代理页仅显示 2 个选项卡：「出口开关」切固定出口或订阅节点，「订阅节点」统一挑节点。",
            "sub",
        )
        guide.setWordWrap(True)
        three = card(
            row(
                label("04   中转与配置", "section"),
                None,
                self.selected,
                self.choose_btn,
            ),
            row(*cards),
            row(
                guide,
                None,
                btn(
                    "高级选项与代理组命名",
                    lambda: advanced.setVisible(not advanced.isVisible()),
                    "link",
                ),
            ),
            advanced,
            gap=8,
        )
        self.source_changed()
        more = (
            label("离线快照  ·  YAML 含私人凭据，请勿分享", "sub")
            if self.demo or core.client()
            else btn(
                "FlClash 官方发布页",
                lambda: QDesktopServices.openUrl(QUrl(core.RELEASES)),
                "link",
            )
        )
        return box(
            (scroll(box(one, two, scenes_card, three, None, gap=10)), 1),
            row(
                more,
                None,
                btn("扫码导入手机", lambda: self.guard(self.share_mobile_from_center)),
                btn("仅生成所选 YAML", lambda: self.real(lambda: self.generate(False))),
                btn(
                    "一键生成并导入所选配置",
                    lambda: self.real(lambda: self.generate(True)),
                    "primary",
                ),
            ),
        )

    def load_scene_config(self):
        base = {
            "enable_scenes": False,
            "quic_reject": False,
            "scenes": rules.default_scenes(),
        }
        if self.demo:
            return base
        try:
            p = core.BASE / "scenes.json"
            if p.exists():
                raw = json.loads(p.read_text("utf8"))
                if isinstance(raw, dict) and "scenes" in raw:
                    return {
                        "enable_scenes": bool(raw.get("enable_scenes", False)),
                        "quic_reject": bool(raw.get("quic_reject", False)),
                        "scenes": rules.normalize_scenes(raw.get("scenes")),
                    }
                if isinstance(raw, dict):
                    return {**base, "scenes": rules.normalize_scenes(raw)}
        except (OSError, ValueError, rules.Problem, TypeError):
            pass
        return base

    def current_scenes(self):
        return {
            k: rules.SCENE_POLICIES[w.currentIndex()]
            for k, w in self.scene_combos.items()
        }

    def save_scenes(self, *_):
        if (
            self.demo
            or not hasattr(self, "scene_combos")
            or not hasattr(self, "rule_mode")
            or not hasattr(self, "quic_opt")
        ):
            return
        try:
            payload = {
                "enable_scenes": self.rule_mode.currentIndex() == 1,
                "quic_reject": self.quic_opt.isChecked(),
                "scenes": self.current_scenes(),
            }
            live.atomic(
                core.BASE / "scenes.json",
                json.dumps(payload, ensure_ascii=False).encode("utf8"),
            )
        except OSError:
            pass

    def reset_scenes(self):
        defaults = rules.default_scenes()
        for k, w in self.scene_combos.items():
            w.blockSignals(True)
            w.setCurrentIndex(rules.SCENE_POLICIES.index(defaults[k]))
            w.blockSignals(False)
        self.save_scenes()

    def reset_source(self, *_):
        self.src_data = None
        self.sub_userinfo = None
        self.stamp = ""
        self.manual.clear()
        self.strategy.setCurrentIndex(0)
        self.selected.setText("自动故障切换")
        self.retry.hide()
        self.summarize()

    def source_changed(self, *_):
        i = self.source.currentIndex()
        self.local.setVisible(i == 0)
        self.files.setVisible(i == 1)
        self.account[0].setVisible(i == 2)
        self.channel.setVisible(i == 2)
        self.checks[0].setChecked(i != 0)
        self.reset_source()
        if self.demo:
            self.local.clear()
            self.local.addItem("示例订阅   ·   8 个节点")
            self.loaded(
                (
                    demo(),
                    "演示快照",
                    {
                        "upload": 2 * 1024**3,
                        "download": 16 * 1024**3,
                        "total": 100 * 1024**3,
                        "expire": 1830211200,
                    },
                )
            )
        elif i == 0 and hasattr(self, "stack") and self.isVisible():
            self.reload_catalog()

    def reload_catalog(self):
        ident = self.local.currentData()
        try:
            items = sources.catalog(live.HOME)
        except rules.Problem as e:
            self.summary.setText(str(e))
            return
        self.local.blockSignals(True)
        self.local.clear()
        for n, title, count, _ in items:
            self.local.addItem(f"{title}   ·   {count} 个节点", n)
        if ident is not None:
            self.local.setCurrentIndex(self.local.findData(ident))
        self.local.blockSignals(False)
        if self.local.currentData() != ident:
            self.reset_source()
        if not items:
            self.summary.setText("未找到可读取的本机订阅，可改用本地 YAML 或 HTTPS。")

    def loaded(self, result):
        previous = self.manual.text()
        if len(result) == 3:
            self.src_data, self.stamp, self.sub_userinfo = result
        else:
            self.src_data, self.stamp = result
            self.sub_userinfo = None
        if previous and not any(
            isinstance(p, dict) and p.get("name") == previous
            for p in self.src_data["proxies"]
        ):
            self.manual.clear()
            self.strategy.setCurrentIndex(0)
            self.selected.setText("自动故障切换")
        elif previous:
            self.selected.setText(previous[:23])
        self.retry.hide()
        self.summarize()

    def read_source(self):
        if self.demo:
            return self.loaded(
                (
                    demo(),
                    "演示快照",
                    {
                        "upload": 2 * 1024**3,
                        "download": 16 * 1024**3,
                        "total": 100 * 1024**3,
                        "expire": 1830211200,
                    },
                )
            )
        i = self.source.currentIndex()
        if i == 0:
            self.reload_catalog()
            ident = self.local.currentData()
            if ident is not None:
                self.job(
                    lambda: (
                        *sources.profile(live.HOME, ident),
                        sources.subscription_info(live.HOME, ident),
                    ),
                    self.loaded,
                )
        elif i == 1:
            f = QFileDialog.getOpenFileName(
                self, "读取订阅", "", "YAML (*.yaml *.yml)"
            )[0]
            if f:
                self.reset_source()
                self.job(lambda: sources.read(Path(f)), self.loaded)
        else:
            self.fetch(CHANNELS[self.channel.currentIndex()])

    def fetch(self, channel, approved=False):
        if self.demo:
            return
        url = self.account[0].text().strip()
        if not approved and not self.yes("将通过所选通道访问订阅服务器，继续吗？"):
            return

        def work():
            try:
                text, hdr_info = sources.download_with_userinfo(
                    url,
                    channel,
                    control.mixed() if channel == "flclash" else None,
                    approved,
                )
                obj = rules.parse_sub(text)
                if not obj or sources.generated(obj):
                    raise rules.Problem("请提供含独立节点的标准 YAML 订阅")
                return obj, "HTTPS 快照", hdr_info
            except rules.Problem as e:
                return (None, e)

        def finish(res):
            if res[0]:
                return self.loaded(res)
            _, detail = res
            if (
                isinstance(detail, sources.CrossHost)
                and not approved
                and self.yes(str(detail))
            ):
                return self.fetch(channel, detail.pair)
            self.reset_source()
            self.summary.setText(str(detail))
            self.retry.setVisible(
                channel != "flclash"
                and (core.port_app(control.mixed()) or "").casefold()
                == "flclashcore.exe"
            )

        self.job(work, finish)

    def summarize(self, *_):
        n = self.current_names()
        try:
            names = [
                rules.display_name(
                    self.account[1].text(),
                    n["static"],
                    MODES[self.display.currentIndex()],
                    c,
                )
                for c in (True, False)
            ]
        except (ValueError, rules.Problem):
            names = ["链式静态 · 请填写出口"]
        self.preview.setText(names[0][:32])
        obj = self.src_data or {}
        self.usable, self.skipped = rules.clean_nodes(
            obj,
            self.filters.text(),
            [
                x
                for x in (
                    names
                    + [
                        self.main_name.text(),
                        self.sub_name.text(),
                        n["relay"],
                        n["auto"],
                    ]
                )
                if x
            ],
        )
        if obj:
            quota = sources.userinfo_summary(self.sub_userinfo)
            tail = f"   ·   {quota}" if quota else ""
            self.summary.setText(
                f"识别 {len(obj['proxies'])}   /   可选 {len(self.usable)}   /   过滤 {len(self.skipped)}     ·     {len(obj.get('proxy-groups', []))} 组   {len(obj.get('rules', []))} 条规则     ·     {self.stamp}{tail}"
            )
        else:
            self.summary.setText("请读取订阅。仅生成独立静态出口时可跳过此步。")

    def choose(self):
        if not self.src_data:
            return self.tell("请先读取节点。")
        picker = Picker(self)
        if picker.exec():
            t, i, n = picker.choice
            self.strategy.setCurrentIndex(i)
            self.manual.setText(n)
            self.selected.setText(t[:23])

    def reasons(self):
        self.tell(
            "\n".join(f"{a} · {b}" for a, b in self.skipped[:12])
            + "\n完整列表可在节点选择器查看。"
            if self.skipped
            else "没有被过滤的节点。"
        )

    def generate(self, send):
        selected = {
            k: rules._check_name(w.text(), "配置名", filename=True)
            for k, w, c in zip(KINDS, self.titles, self.checks)
            if c.isChecked()
        }
        if not selected or len(set(n.casefold() for n in selected.values())) != len(
            selected
        ):
            raise rules.Problem("请选择配置并使用独立名称")
        if set(selected) - {"standalone"} and not self.src_data:
            raise rules.Problem("请先读取订阅节点。")
        if "combined" in selected and self.saved != self.rows:
            raise rules.Problem("请先确认分流修改")
        exe = core.client()
        if send and not exe:
            raise rules.Problem("未检测到客户端，请先安装或仅生成 YAML")
        if not self.yes(
            "将在私人目录生成含明文凭据的配置。"
            + ("将逐份交给 FlClash，可能影响当前连接。" if send else "")
            + "继续吗？"
        ):
            return
        source = self.src_data
        d = self.snapshot()
        names = d["names"]
        names["profile"] = selected.get("combined", "链式组合")
        opts = dict(
            protocol=d["options"][0],
            names=names,
            ip_display=MODES[self.display.currentIndex()],
            main=self.main_name.text(),
            subscription=self.sub_name.text(),
            preferred=self.manual.text(),
            strategy=d["options"][1],
            filters=self.filters.text(),
            rows=d["rules"],
            scenes=self.current_scenes(),
            enable_scenes=self.rule_mode.currentIndex() == 1,
            quic_reject=self.quic_opt.isChecked(),
        )

        userinfo_hdr = sources.format_userinfo(self.sub_userinfo)

        def work():
            raws = rules.build_selected(selected, source, d["account"], **opts)
            results = []
            for k, raw in raws.items():
                try:
                    p = core.store_yaml(raw, profile_name=selected[k])
                    status = "已保存 " + p.name
                    if send:
                        ev, _ = core.send_profile(
                            p,
                            exe,
                            display_name=selected[k],
                            userinfo=userinfo_hdr if k != "standalone" else "",
                        )
                        status += " · " + (
                            "客户端已读取" if ev.wait(10) else "未确认读取"
                        )
                    results.append(status)
                except (rules.Problem, OSError):
                    results.append(selected[k] + " · 未完成，请核对私人目录与客户端")
            return "\n".join(results) + (
                "\n读取不代表生效。请选中对应配置，核对节点数量和历史选择，再保存分流并体检。"
                + (
                    "\n已同步导入当前流量/到期快照；后续实时余额刷新仍以 FlClash 内原订阅为准。"
                    if userinfo_hdr and set(selected) - {"standalone"}
                    else ""
                )
                if send
                else ""
            )

        self.job(work, self.tell)

    def share_mobile_from_center(self):
        if self.demo:
            QrDialog(self, "", "链式组合", demo=True).exec()
            return
        selected = {
            k: rules._check_name(w.text(), "配置名", filename=True)
            for k, w, c in zip(KINDS, self.titles, self.checks)
            if c.isChecked()
        }
        kind = (
            "combined"
            if "combined" in selected
            else ("standalone" if "standalone" in selected else "original")
        )
        title = selected.get(kind) or "链式组合"
        if kind != "standalone" and not self.src_data:
            raise rules.Problem("请先在「01 订阅来源」读取订阅节点，再扫码导入手机。")
        if not self.yes(
            f"将基于「{title}」生成移动端自包含配置，并临时在局域网开放 90 秒一次性扫码下载（含明文凭据，不经云端）。继续吗？"
        ):
            return
        d = self.snapshot()
        names = d["names"]
        names["profile"] = title
        opts = dict(
            protocol=d["options"][0],
            names=names,
            ip_display=MODES[self.display.currentIndex()],
            main=self.main_name.text(),
            subscription=self.sub_name.text(),
            preferred=self.manual.text(),
            strategy=d["options"][1],
            filters=self.filters.text(),
            rows=d["rules"],
            scenes=self.current_scenes(),
            enable_scenes=self.rule_mode.currentIndex() == 1,
            quic_reject=self.quic_opt.isChecked(),
        )
        raw = rules.build_selected({kind: title}, self.src_data, d["account"], **opts)[
            kind
        ]
        body = lan.mobile_yaml(raw)
        userinfo_hdr = (
            sources.format_userinfo(self.sub_userinfo) if kind != "standalone" else ""
        )
        QrDialog(self, body, title, userinfo=userinfo_hdr).exec()

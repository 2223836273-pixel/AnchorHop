import os
import subprocess
import sys
import unittest


class Layout(unittest.TestCase):
    def test_screens(self):
        for scale in (1, 1.25):
            subprocess.run(
                [sys.executable, "-B", "-m", "tests.test_ui", str(scale)],
                check=True,
                timeout=30,
                env=dict(os.environ, QT_SCALE_FACTOR=str(scale)),
            )


if __name__ == "__main__":
    from unittest.mock import patch

    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtWidgets import QApplication, QPushButton

    from frontend_qt.window import Window

    app = QApplication([])
    app.setStyle("Fusion")
    scale = float(sys.argv[1])
    with (
        patch("backend.anchorhop.live.readrows", side_effect=AssertionError),
        patch("backend.anchorhop.core.client", side_effect=AssertionError),
        patch("backend.anchorhop.control.read_api", side_effect=AssertionError),
    ):
        w = Window(True)
        w.setMinimumSize(960, min(640, int(688 / scale)))
        w.show()
        for width, height in [(int(1366 / scale) - 16, int(688 / scale)), (960, 640)]:
            w.resize(width, height)
            for theme in [1, 2]:
                w.theme.setCurrentIndex(theme)
                for i, targets in enumerate(
                    [
                        ["走固定出口", "走订阅节点", "手机扫码", "开始体检", "前往配置"],
                        ["保存并应用分流", "恢复上次保存前", "添加"],
                        ["扫码导入手机", "一键生成并导入所选配置", "仅生成所选 YAML"],
                        ["修复重连", "控制器设置"],
                        ["开始六段体检", "前往网络急救", "复制脱敏诊断信息"],
                        ["开始全面诊断", "修复记录与回滚", "复制脱敏急救报告"],
                        ["创建桌面快捷方式"],
                    ]
                ):
                    w.go(i)
                    for _ in range(3):
                        app.processEvents()
                    assert w.width() <= width and w.height() <= height, (
                        i,
                        w.size(),
                        width,
                        height,
                    )
                    buttons = {
                        b.text(): b
                        for b in w.stack.currentWidget().findChildren(QPushButton)
                    }
                    for title in targets:
                        b = buttons[title]
                        rect = QRect(b.mapTo(w, QPoint(0, 0)), b.size())
                        assert (
                            b.isVisible()
                            and w.rect().contains(rect)
                            and b.visibleRegion().boundingRect().contains(b.rect())
                            and b.width() > b.fontMetrics().horizontalAdvance(title)
                        ), (title, rect, b.visibleRegion().boundingRect())
        from frontend_qt.center import Picker

        w.go(2)
        picker = Picker(w)
        picker.search.setText(w.usable[-1]["name"].lower())
        assert len(picker.visible) == 3
        picker.check.setChecked(True)
        picker.search.clear()
        assert len(picker.visible) == 2 + len(w.usable) + len(w.skipped)
        picker.close()
        assert not w.private.isChecked()
        w.go(0)
        app.processEvents()
        assert w.recent.rowCount() >= 1 and "••••" not in w.recent.item(0, 0).text()
        w.go(3)
        w.private.setChecked(True)
        app.processEvents()
        assert "example" not in w.ct.item(0, 1).text()
        assert "••••" in w.recent.item(0, 0).text()
        w.close()
        print("layout + privacy OK", scale)

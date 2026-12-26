import os
import subprocess
import sys
import unittest


class DoctorUI(unittest.TestCase):
    def test_doctor_dialogs_and_privacy(self):
        subprocess.run(
            [sys.executable, "-B", "-m", "tests.test_doctor_ui"],
            check=True,
            timeout=30,
            env=dict(os.environ, QT_SCALE_FACTOR="1"),
        )


if __name__ == "__main__":
    from unittest.mock import patch

    from PySide6.QtWidgets import QApplication, QLabel

    from backend.anchorhop import troubleshoot as doctor
    from backend.anchorhop.troubleshoot.models import (
        DiagnosisItem,
        DiagnosisReport,
        DiffLine,
        Evidence,
        HistoryEntry,
        RepairAction,
        RepairPlan,
        Status,
    )
    from frontend_qt.doctor_history import HistoryDialog
    from frontend_qt.doctor_preview import PreviewDialog
    from frontend_qt.window import Window

    app = QApplication([])
    app.setStyle("Fusion")

    with (
        patch("backend.anchorhop.live.readrows", side_effect=AssertionError),
        patch("backend.anchorhop.core.client", side_effect=AssertionError),
        patch("backend.anchorhop.control.read_api", side_effect=AssertionError),
    ):
        w = Window(True)
        w.show()
        w.go(5)
        for _ in range(3):
            app.processEvents()

        # 1. Demo diagnosis populates all 9 profiles safely
        rep = doctor.run_diagnosis(demo=True)
        assert len(rep.items) == 9
        w.doctor_report = rep
        w.render_doctor_report()
        app.processEvents()
        texts = [lbl.text() for lbl in w.doctor_list.findChildren(QLabel)]
        assert any("纯 TUN 网络" in t for t in texts), texts
        assert any("失效 / 残留本机系统代理" in t for t in texts), texts
        assert any("Codex 应用代理" in t for t in texts), texts
        assert any("Gemini" in t for t in texts), texts
        assert any("Microsoft Store" in t for t in texts), texts
        assert any("冲突网络进程与服务清理" in t for t in texts), texts
        assert any("代理稳定性与链路校准" in t for t in texts), texts
        assert any("Windows TCP 动态端口池" in t for t in texts), texts
        assert any("后台长连接与节能环境" in t for t in texts), texts

        # 1a. Read-only jitter watcher button toggles cleanly in demo mode
        w._toggle_doctor_watcher()
        app.processEvents()
        assert w.doctor_watcher is not None and w.doctor_watcher.running
        w._toggle_doctor_watcher()
        app.processEvents()
        assert not w.doctor_watcher.running

        # 1b. Conflict procs preview dialog defaults ALL items unchecked & confirm disabled
        from PySide6.QtCore import Qt

        cp_item = next(i for i in rep.items if i.item_id == "conflict_procs")
        cp_empty = RepairPlan("conflict_procs", "请先勾选")
        cp_live = RepairPlan(
            "conflict_procs",
            "将清理 1 项",
            (RepairAction("cleanup", "执行勾选清理", False),),
            (DiffLine("verge-mihomo.exe (PID 4120)", 0, "孤儿残留", "仅优雅关闭"),),
            "tok_cp_1",
        )
        with patch.object(doctor, "build_plan", return_value=cp_live) as mock_cp:
            dlg_cp = PreviewDialog(w, cp_item, cp_item.actions[0], cp_empty)
            assert dlg_cp.proc_list is not None and dlg_cp.proc_list.count() == 2
            for row_i in range(dlg_cp.proc_list.count()):
                assert dlg_cp.proc_list.item(row_i).checkState() == Qt.Unchecked
            assert dlg_cp.force_box is not None and not dlg_cp.force_box.isChecked()
            assert not dlg_cp.confirm_btn.isEnabled()
            dlg_cp.proc_list.item(0).setCheckState(Qt.Checked)
            app.processEvents()
            assert mock_cp.called and mock_cp.call_args.args[1]["selected"] == ["demo:1"]
            assert dlg_cp.confirm_btn.isEnabled()
            dlg_cp.close()

        # 2. Preview dialog disables confirm when plan token is empty (demo / blocked)
        demo_item = rep.items[0]
        demo_act = demo_item.actions[0]
        empty_plan = doctor.build_plan(demo_item.item_id, {"action": "demo"})
        assert not empty_plan.token
        dlg_empty = PreviewDialog(w, demo_item, demo_act, empty_plan)
        assert not dlg_empty.confirm_btn.isEnabled()
        dlg_empty.close()

        # 3. Preview dialog enables confirm when valid token present + gemini lock toggle
        gem_item = DiagnosisItem(
            "gemini_flags",
            "Gemini 原生代理解析（实验性）",
            Status.WARN,
            "可尝试兼容修复",
            [Evidence("路径", r"C:\Users\alice\AppData\Roaming\gemini\flags")],
            [RepairAction("resolver", "启用代理解析器")],
        )
        gem_plan = RepairPlan(
            "gemini_flags",
            "启用代理解析",
            (gem_item.actions[0],),
            (DiffLine("default.json", 0, "flags.45927467 = false", "true"),),
            "tok123456",
        )
        with patch.object(doctor, "build_plan", return_value=gem_plan) as mock_bp:
            dlg_gem = PreviewDialog(w, gem_item, gem_item.actions[0], gem_plan)
            assert dlg_gem.confirm_btn.isEnabled()
            assert dlg_gem.diff_table.isColumnHidden(1)
            assert dlg_gem.lock_box is not None and not dlg_gem.lock_box.isChecked()
            dlg_gem.lock_box.setChecked(True)
            app.processEvents()
            assert mock_bp.called and mock_bp.call_args.args[1]["lock_readonly"] is True
            dlg_gem.close()

        # 4. Privacy mask redacts sensitive paths & IPs inside doctor evidence
        live_like = DiagnosisReport(
            [
                DiagnosisItem(
                    "tun_network",
                    "纯 TUN 网络",
                    Status.ERROR,
                    "假 IP 28.0.0.14 落在物理网卡",
                    [Evidence("用户路径", r"C:\Users\alice\demo 28.0.0.14")],
                    [],
                )
            ],
            demo=False,
        )
        w.doctor_report = live_like
        w.private.setChecked(True)
        app.processEvents()
        masked = " ".join(lbl.text() for lbl in w.doctor_list.findChildren(QLabel))
        assert "28.0.0.14" not in masked and "alice" not in masked, masked
        w.private.setChecked(False)

        # 5. History dialog rollback button state
        entries = [
            HistoryEntry("e1", "codex_env", "2026-12-24T01:00:00+00:00", "修正端口", "applied"),
            HistoryEntry("e2", "gemini_flags", "2026-12-24T00:30:00+00:00", "开关恢复", "restored"),
        ]
        w.demo = False
        with patch.object(doctor, "list_history", return_value=entries):
            hd = HistoryDialog(w)
            assert hd.tbl.rowCount() == 2
            hd.tbl.selectRow(0)
            app.processEvents()
            assert hd.rollback_btn.isEnabled()
            hd.tbl.selectRow(1)
            app.processEvents()
            assert not hd.rollback_btn.isEnabled()
            hd.close()

        w.demo = True
        w.close()
        print("doctor UI OK")

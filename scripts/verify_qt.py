"""Native Windows window and controlled Qt file drop. Does not move the mouse."""

import subprocess
import sys
import tempfile
from pathlib import Path


def probe():
    from PySide6 import __version__
    from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent
    from PySide6.QtWidgets import QApplication, QWidget

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from win32com.shell import shell

    from backend.anchorhop import identity, shortcuts

    shell.SetCurrentProcessExplicitAppUserModelID(shortcuts.APP_ID)
    app = QApplication([])
    received = []

    class Target(QWidget):
        def dragEnterEvent(self, e):
            if e.mimeData().hasUrls():
                e.acceptProposedAction()

        def dropEvent(self, e):
            received.extend(Path(u.toLocalFile()) for u in e.mimeData().urls())
            e.acceptProposedAction()

    w = Target()
    w.setWindowTitle("AnchorHop Qt probe")
    w.setAcceptDrops(True)
    w.show()
    app.processEvents()
    assert w.isVisible() and w.winId()
    with tempfile.TemporaryDirectory() as d:
        exe = Path(d) / "演示 程序.exe"
        exe.touch()
        link = exe.with_name("应用 快捷方式.lnk")
        shortcuts._write(link, exe)
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(p)) for p in (exe, link)])
        for event in [QDragEnterEvent, QDropEvent]:
            e = event(QPoint(5, 5), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
            QApplication.sendEvent(w, e)
            assert e.isAccepted()
        assert received == [exe, link]
        assert all(identity.resolve_file(p)[0] == exe.name for p in received)
        print(
            "Qt",
            __version__,
            "window OK, DPR",
            w.devicePixelRatioF(),
            "Qt events + Unicode EXE/LNK + target OK",
        )
    w.close()


if __name__ == "__main__":
    if "--child" in sys.argv:
        probe()
    else:
        import os

        for scale in ("1", "1.25", "1.5", "1.75", "2"):
            subprocess.run(
                [sys.executable, __file__, "--child"],
                env=dict(os.environ, QT_SCALE_FACTOR=scale),
                check=True,
                timeout=15,
            )

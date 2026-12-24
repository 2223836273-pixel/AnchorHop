import sys

from win32com.shell import shell

from backend.anchorhop.shortcuts import APP_ID


def main():
    shell.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from frontend_qt.window import ART, Window

    app = QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    check = "--self-test" in sys.argv
    w = Window(check or "--demo" in sys.argv)
    if check:
        from backend.anchorhop import identity, live, shortcuts, transfer

        assert len(live.SETS) == 16 and shortcuts.known_folder().is_absolute()
        assert (
            identity.icon_png(sys.executable)
            and transfer.smart("192.0.2.1:8080:user:test")[0] == "socks5"
        )
    app.setWindowIcon(w.windowIcon())
    w.show()
    if check or "--smoke-exit" in sys.argv:

        def finish():
            try:
                assert not w.windowIcon().isNull() and (ART / "anchorhop.ico").is_file()
                assert shell.GetCurrentProcessExplicitAppUserModelID() == APP_ID
                assert w.isVisible() and w.stack.count() == 7
                if check:
                    from backend.anchorhop import troubleshoot as doctor

                    assert len(doctor.run_diagnosis(demo=True).items) == 4
                    for i in range(7):
                        w.go(i)
                        app.processEvents()
                        assert not w.grab().isNull()
                app.exit(0)
            except (AssertionError, OSError, RuntimeError):
                app.exit(2)

        QTimer.singleShot(150, finish)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
os.environ["QT_SCALE_FACTOR"] = "1"
from PySide6.QtWidgets import QApplication

from frontend_qt.window import Window

app = QApplication([])
app.setStyle("Fusion")
w = Window(True)
w.resize(1280, 800)
w.show()
for i, name in [
    (0, "hero-dark"),
    (0, "hero-light"),
    (1, "routing-dark"),
    (2, "setup-dark"),
    (4, "diagnostics-dark"),
]:
    w.theme.setCurrentIndex(2 if "light" in name else 1)
    w.go(i)
    for _ in range(4):
        app.processEvents()
    img = w.grab()
    print(name, img.size())
    assert img.save(str(root / "docs/images" / (name + ".png")))
from frontend_qt.center import Picker

w.go(2)
picker = Picker(w)
picker.show()
app.processEvents()
assert picker.grab().save(str(root / "docs/images/node-picker-dark.png"))
picker.close()
from PySide6.QtWidgets import QPushButton, QScrollArea
page=w.stack.currentWidget()
next(b for b in page.findChildren(QPushButton) if "高级选项" in b.text()).click()
for _ in range(4):
    app.processEvents()
bar=page.findChild(QScrollArea).verticalScrollBar()
bar.setValue(bar.maximum())
app.processEvents()
assert w.grab().save(str(root/'docs/images/setup-advanced-dark.png'))
from frontend_qt.center import QrDialog
qrd = QrDialog(w, "", "链式组合", demo=True)
qrd.show()
for _ in range(4):
    app.processEvents()
assert qrd.grab().save(str(root / "docs/images/qr-mobile-dark.png"))
qrd.close()
w.close()

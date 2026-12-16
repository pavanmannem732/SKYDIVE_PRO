"""Gate 3 deterministic tests: Input execution (VirtualDesk SendInput + Unicode)."""

from __future__ import annotations

import ctypes
import time

from PySide6 import QtCore, QtWidgets

from skydive.capture import ensure_dpi_awareness
from skydive.executor import send_hotkey, send_mouse_click, send_text_unicode


def _pump(app: QtWidgets.QApplication) -> None:
    app.processEvents()
    time.sleep(0.08)
    app.processEvents()


def test_g3_01_03_04_click_exact_and_unicode_text() -> None:
    ensure_dpi_awareness()
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    win = QtWidgets.QWidget()
    win.setWindowTitle("SkyDive Gate 3 Input Test")
    win.setWindowFlags(QtCore.Qt.WindowType.WindowStaysOnTopHint)
    win.setGeometry(200, 200, 420, 180)

    clicked = {"count": 0}
    btn = QtWidgets.QPushButton("Click Me", win)
    btn.setGeometry(20, 20, 140, 40)
    btn.clicked.connect(lambda: clicked.__setitem__("count", clicked["count"] + 1))

    edit = QtWidgets.QLineEdit(win)
    edit.setGeometry(20, 80, 360, 40)

    win.show()
    ctypes.windll.user32.ShowWindow(int(win.winId()), 9)
    ctypes.windll.user32.SetForegroundWindow(int(win.winId()))
    app.processEvents()
    time.sleep(0.2)
    app.processEvents()

    dpr = win.devicePixelRatioF()

    # G3-01: Click button via VirtualDesk SendInput at physical screen center
    btn_global = btn.mapToGlobal(btn.rect().center())
    send_mouse_click(int(btn_global.x() * dpr), int(btn_global.y() * dpr))
    _pump(app)
    assert clicked["count"] == 1

    # G3-03: Exact ASCII + punctuation string
    edit_global = edit.mapToGlobal(edit.rect().center())
    send_mouse_click(int(edit_global.x() * dpr), int(edit_global.y() * dpr))
    _pump(app)

    exact = "Hello SkyDive 123 !@#"
    send_text_unicode(exact, char_delay_s=0.008)
    _pump(app)
    assert edit.text() == exact

    # Clear via Ctrl+A + Backspace, then G3-04: Unicode string
    send_hotkey(["ctrl", "a"])
    _pump(app)
    send_hotkey(["backspace"])
    _pump(app)

    uni = "café ✓"
    send_text_unicode(uni, char_delay_s=0.008)
    _pump(app)
    win.close()
    app.processEvents()
    assert edit.text() == uni

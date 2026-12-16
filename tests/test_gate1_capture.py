"""Gate 1 tests: Screen capture (G1-01, G1-02, G1-04, G1-05)."""

from __future__ import annotations

import ctypes
import logging
import subprocess
import time

from PySide6 import QtCore, QtGui, QtWidgets

from skydive.capture import (
    capture_desktop_with_fallback,
    capture_virtual_desktop,
    capture_window,
    ensure_dpi_awareness,
)
from skydive.overlay import WDA_EXCLUDEFROMCAPTURE, WDA_NONE


def test_g1_01_full_desktop_physical_size() -> None:
    ensure_dpi_awareness()
    user32 = ctypes.windll.user32
    expected_w = user32.GetSystemMetrics(78)
    expected_h = user32.GetSystemMetrics(79)
    img, rect = capture_virtual_desktop()
    assert img.width == expected_w
    assert img.height == expected_h
    assert rect.width == expected_w
    assert rect.height == expected_h


def test_g1_02_single_window_capture() -> None:
    proc = subprocess.Popen(["notepad.exe"])
    try:
        hwnd = 0
        for _ in range(30):
            time.sleep(0.1)
            fg = ctypes.windll.user32.GetForegroundWindow()
            buf = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetWindowTextW(fg, buf, 256)
            if "Notepad" in buf.value:
                hwnd = fg
                break
        assert hwnd != 0, "Notepad window did not open in time."
        img, rect = capture_window(hwnd)
        assert img.width == rect.width and img.height == rect.height
        assert img.width > 100 and img.height > 100
    finally:
        proc.terminate()


def test_g1_04_fallback_capture(caplog) -> None:
    with caplog.at_level(logging.INFO):
        img, rect, method = capture_desktop_with_fallback(force_fallback=True)
    assert method == "imagegrab_fallback"
    assert img.width > 0 and img.height > 0
    assert "ImageGrab fallback" in caplog.text


def test_g1_05_overlay_exclusion() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    box = QtWidgets.QWidget()
    box.setWindowFlags(
        QtCore.Qt.WindowType.FramelessWindowHint
        | QtCore.Qt.WindowType.WindowStaysOnTopHint
        | QtCore.Qt.WindowType.Tool
    )
    box.setGeometry(120, 120, 160, 160)
    pal = box.palette()
    pal.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor(255, 0, 255))
    box.setAutoFillBackground(True)
    box.setPalette(pal)
    box.show()
    app.processEvents()
    time.sleep(0.15)

    hwnd = int(box.winId())

    # 1) Exclusion ON -> magenta should NOT appear at (200, 200)
    ok_on = ctypes.windll.user32.SetWindowDisplayAffinity(
        ctypes.c_void_p(hwnd), ctypes.c_uint(WDA_EXCLUDEFROMCAPTURE)
    )
    assert ok_on
    app.processEvents()
    time.sleep(0.15)
    img_excl, rect = capture_virtual_desktop()
    px_excl = img_excl.getpixel((200 - rect.left, 200 - rect.top))
    assert px_excl != (255, 0, 255), f"Excluded overlay leaked into capture: {px_excl}"

    # 2) Exclusion OFF -> magenta SHOULD appear at (200, 200)
    ok_off = ctypes.windll.user32.SetWindowDisplayAffinity(
        ctypes.c_void_p(hwnd), ctypes.c_uint(WDA_NONE)
    )
    assert ok_off
    app.processEvents()
    time.sleep(0.15)
    img_vis, _ = capture_virtual_desktop()
    px_vis = img_vis.getpixel((200 - rect.left, 200 - rect.top))
    box.close()
    app.processEvents()
    assert px_vis == (255, 0, 255), f"Visible overlay did not appear in capture: {px_vis}"


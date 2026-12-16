"""Gate 2 tests: UI grounding (G2-01 through G2-06)."""

from __future__ import annotations

import ctypes
import logging
import os
import statistics
import subprocess
import time

from PySide6 import QtCore, QtWidgets

from skydive.capture import capture_virtual_desktop
from skydive.uia_grounding import clear_uia_cache, extract_foreground_grounding


def _ensure_notepad_foreground(timeout_s: float = 5.0) -> tuple[subprocess.Popen, int]:
    proc = subprocess.Popen(["notepad.exe"])
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        fg = ctypes.windll.user32.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetWindowTextW(fg, buf, 256)
        if "notepad" in buf.value.lower():
            return proc, fg
        # Fallback: find any top-level Notepad window and bring to foreground
        found = 0

        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            nonlocal found
            if ctypes.windll.user32.IsWindowVisible(hwnd):
                b = ctypes.create_unicode_buffer(256)
                ctypes.windll.user32.GetWindowTextW(hwnd, b, 256)
                if "notepad" in b.value.lower():
                    found = hwnd
                    return False
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        ctypes.windll.user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
        if found:
            ctypes.windll.user32.ShowWindow(found, 9)
            ctypes.windll.user32.SetForegroundWindow(found)
            return proc, found
        time.sleep(0.15)
    return proc, 0


def test_g2_01_and_g2_06_notepad_elements_and_som() -> None:
    proc, hwnd = _ensure_notepad_foreground()
    try:
        assert hwnd != 0, "Notepad did not come to foreground"
        time.sleep(0.3)
        img, rect = capture_virtual_desktop()
        snap = extract_foreground_grounding(img, rect, max_nodes=120, max_depth=8)
        assert len(snap.elements) > 0
        assert snap.annotated_image.tobytes() != snap.raw_image.tobytes()
    finally:
        proc.terminate()


def test_g2_02_and_g2_03_cap_and_speed_notepad() -> None:
    proc, hwnd = _ensure_notepad_foreground()
    try:
        assert hwnd != 0, "Notepad did not come to foreground"
        img, rect = capture_virtual_desktop()
        times_ms = []
        for _ in range(10):
            t0 = time.perf_counter()
            snap = extract_foreground_grounding(img, rect, max_nodes=80, max_depth=6)
            times_ms.append((time.perf_counter() - t0) * 1000.0)
            assert len(snap.elements) <= 80
        med = statistics.median(times_ms)
        assert med <= 300.0, f"Median Notepad UIA extraction too slow: {med:.1f} ms"
    finally:
        proc.terminate()


def test_g2_04_uia_cache_hit_and_refresh(caplog) -> None:
    clear_uia_cache()
    img, rect = capture_virtual_desktop()
    with caplog.at_level(logging.INFO):
        extract_foreground_grounding(img, rect, max_nodes=40, max_depth=4, cache_ttl_s=0.5)
        extract_foreground_grounding(img, rect, max_nodes=40, max_depth=4, cache_ttl_s=0.5)
        time.sleep(0.55)
        extract_foreground_grounding(img, rect, max_nodes=40, max_depth=4, cache_ttl_s=0.5)
    assert "UIA cache hit" in caplog.text
    assert caplog.text.count("UIA cache refresh") >= 2


def test_g2_05_password_redaction() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    dlg = QtWidgets.QWidget()
    dlg.setWindowTitle("SkyDive Password Test")
    dlg.setGeometry(150, 150, 320, 100)
    edit = QtWidgets.QLineEdit(dlg)
    edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
    secret = "SuperSecret123!"
    edit.setText(secret)
    edit.setGeometry(20, 20, 260, 40)
    dlg.show()
    dlg.activateWindow()
    dlg.raise_()
    app.processEvents()
    time.sleep(0.25)

    img, rect = capture_virtual_desktop()
    snap = extract_foreground_grounding(img, rect, max_nodes=80, max_depth=6)
    dlg.close()
    app.processEvents()

    prompt_text = snap.format_elements_for_prompt()
    assert secret not in prompt_text
    if snap.password_rects:
        pw = snap.password_rects[0]
        cx, cy = pw.center
        assert snap.raw_image.getpixel((cx - rect.left, cy - rect.top)) == (0, 0, 0)

"""Deterministic tests for G2-03 (Settings UIA speed) and G3-02 (secondary monitor click)."""

from __future__ import annotations

import ctypes
import os
import statistics
import time

from PySide6 import QtCore, QtWidgets

from skydive.capture import capture_virtual_desktop, ensure_dpi_awareness
from skydive.evidence import write_test_evidence
from skydive.executor import send_mouse_click
from skydive.uia_grounding import extract_foreground_grounding, find_window_by_process


def test_g2_03_settings_extraction_speed() -> None:
    os.startfile("ms-settings:")
    time.sleep(1.5)
    hwnd = find_window_by_process("applicationframehost.exe")
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 9)
        ctypes.windll.user32.SetForegroundWindow(hwnd)
        time.sleep(0.3)

    img, rect = capture_virtual_desktop()
    times_ms = []
    for _ in range(10):
        t0 = time.perf_counter()
        snap = extract_foreground_grounding(img, rect, max_nodes=120, max_depth=8)
        times_ms.append((time.perf_counter() - t0) * 1000.0)
        assert len(snap.elements) <= 120

    med = statistics.median(times_ms)
    passed = med <= 500.0
    write_test_evidence(
        "G2",
        "G2-03",
        passed,
        {"settings_median_ms": round(med, 2), "samples_ms": [round(t, 2) for t in times_ms]},
        [f"Settings UIA median={med:.2f}ms (limit 500ms)"],
    )
    assert passed, f"Settings median {med:.1f}ms > 500ms"


def test_g3_02_secondary_monitor_click() -> None:
    ensure_dpi_awareness()
    vw = ctypes.windll.user32.GetSystemMetrics(78)
    if vw <= 1920:
        # Single monitor environment; skip secondary monitor assertion
        return

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    screens = app.screens()
    if len(screens) < 2:
        return

    sec_geo = screens[1].geometry()
    win = QtWidgets.QWidget()
    win.setWindowTitle("SkyDive Secondary Monitor Test")
    win.setWindowFlags(QtCore.Qt.WindowType.WindowStaysOnTopHint)
    win.setGeometry(sec_geo.x() + 100, sec_geo.y() + 100, 320, 140)
    clicked = {"count": 0}
    btn = QtWidgets.QPushButton("Secondary", win)
    btn.setGeometry(20, 20, 140, 40)
    btn.clicked.connect(lambda: clicked.__setitem__("count", clicked["count"] + 1))

    win.show()
    ctypes.windll.user32.ShowWindow(int(win.winId()), 9)
    ctypes.windll.user32.SetForegroundWindow(int(win.winId()))
    app.processEvents()
    time.sleep(0.35)
    app.processEvents()

    dpr = win.devicePixelRatioF()
    from ctypes import wintypes

    client_origin = wintypes.POINT(0, 0)
    ctypes.windll.user32.ClientToScreen(int(win.winId()), ctypes.byref(client_origin))
    btn_center = btn.mapTo(win, btn.rect().center())
    phys_x = int(client_origin.x + btn_center.x() * dpr)
    phys_y = int(client_origin.y + btn_center.y() * dpr)

    for _ in range(10):
        send_mouse_click(phys_x, phys_y)
        app.processEvents()
        time.sleep(0.05)
        app.processEvents()

    win.close()
    app.processEvents()
    passed = clicked["count"] == 10
    write_test_evidence(
        "G3",
        "G3-02",
        passed,
        {"secondary_monitor_clicks": clicked["count"], "expected": 10},
        [f"Secondary monitor 10/10 clicks: got {clicked['count']}"],
    )
    assert passed

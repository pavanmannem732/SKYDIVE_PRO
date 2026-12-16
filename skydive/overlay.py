"""Transparent, click-through Guidance Mode overlay excluded from screen capture."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from typing import Optional

from skydive.capture import Rect

WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def exclude_hwnd_from_capture(hwnd: int) -> bool:
    """Apply WDA_EXCLUDEFROMCAPTURE so screenshots never see the overlay."""
    if not hwnd:
        return False
    try:
        res = ctypes.windll.user32.SetWindowDisplayAffinity(
            ctypes.c_void_p(hwnd),
            ctypes.c_uint(WDA_EXCLUDEFROMCAPTURE),
        )
        return bool(res)
    except Exception:
        return False


@dataclass(frozen=True)
class HighlightTarget:
    """Visual highlight instruction for Guidance Mode."""

    rect: Rect
    label: str
    status_text: str = "SkyDive Active • Ctrl+Alt+Shift+K to Stop"


def create_overlay_window(screen_rect: Optional[Rect] = None):
    """Create a PySide6 transparent, click-through overlay excluded from capture."""
    from PySide6 import QtCore, QtGui, QtWidgets

    class GuidanceOverlay(QtWidgets.QWidget):
        def __init__(self, bounds: Optional[Rect]) -> None:
            super().__init__()
            self._target: Optional[HighlightTarget] = None
            self._bounds = bounds
            self.setWindowFlags(
                QtCore.Qt.WindowType.FramelessWindowHint
                | QtCore.Qt.WindowType.WindowStaysOnTopHint
                | QtCore.Qt.WindowType.Tool
                | QtCore.Qt.WindowType.WindowTransparentForInput
            )
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
            self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            if bounds is not None:
                self.setGeometry(bounds.left, bounds.top, bounds.width, bounds.height)
            else:
                geo = QtWidgets.QApplication.primaryScreen().virtualGeometry()
                self.setGeometry(geo)

        def showEvent(self, event: QtGui.QShowEvent) -> None:
            super().showEvent(event)
            exclude_hwnd_from_capture(int(self.winId()))

        def set_target(self, target: Optional[HighlightTarget]) -> None:
            self._target = target
            self.update()

        def paintEvent(self, event: QtGui.QPaintEvent) -> None:
            painter = QtGui.QPainter(self)
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

            # Recording indicator pill (top-right, excluded from capture)
            pill_text = (
                self._target.status_text
                if self._target
                else "SkyDive Active • Ctrl+Alt+Shift+K to Stop"
            )
            font = QtGui.QFont("Segoe UI", 10, QtGui.QFont.Weight.DemiBold)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            pw = metrics.horizontalAdvance(pill_text) + 24
            ph = 30
            px = max(12, self.width() - pw - 16)
            py = 14
            painter.setBrush(QtGui.QColor(15, 23, 42, 215))
            painter.setPen(QtGui.QPen(QtGui.QColor(56, 189, 248, 220), 1.5))
            painter.drawRoundedRect(px, py, pw, ph, 8, 8)
            painter.setPen(QtGui.QColor(248, 250, 252))
            painter.drawText(px + 12, py + 20, pill_text)

            if self._target is None:
                return

            gx = self.geometry().x()
            gy = self.geometry().y()
            r = self._target.rect
            rx = r.left - gx
            ry = r.top - gy
            rw = max(8, r.width)
            rh = max(8, r.height)

            pen = QtGui.QPen(QtGui.QColor(14, 165, 233), 3)
            painter.setPen(pen)
            painter.setBrush(QtGui.QColor(14, 165, 233, 35))
            painter.drawRoundedRect(rx - 3, ry - 3, rw + 6, rh + 6, 6, 6)

            if self._target.label:
                lw = metrics.horizontalAdvance(self._target.label) + 18
                lh = 26
                lx = max(4, rx)
                ly = max(4, ry - lh - 6)
                painter.setBrush(QtGui.QColor(14, 165, 233, 235))
                painter.setPen(QtCore.Qt.PenStyle.NoPen)
                painter.drawRoundedRect(lx, ly, lw, lh, 6, 6)
                painter.setPen(QtGui.QColor(255, 255, 255))
                painter.drawText(lx + 9, ly + 17, self._target.label)

    return GuidanceOverlay(screen_rect)


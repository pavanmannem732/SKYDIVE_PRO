"""DPI-aware screen capture and password-field redaction for Windows."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass
from typing import Iterable, Tuple

import mss
from PIL import Image, ImageDraw, ImageGrab

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Rect:
    """Axis-aligned rectangle in physical screen coordinates."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    @property
    def center(self) -> Tuple[int, int]:
        return (self.left + self.right) // 2, (self.top + self.bottom) // 2


_dpi_initialized = False


def ensure_dpi_awareness() -> None:
    """Enable Per-Monitor V2 DPI awareness so coordinates match physical pixels."""
    global _dpi_initialized
    if _dpi_initialized:
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    _dpi_initialized = True


def capture_virtual_desktop() -> Tuple[Image.Image, Rect]:
    """Capture the full Windows virtual desktop (all monitors) as an RGB PIL Image."""
    img, rect, _ = capture_desktop_with_fallback(force_fallback=False)
    return img, rect


def capture_desktop_with_fallback(force_fallback: bool = False) -> Tuple[Image.Image, Rect, str]:
    """Capture virtual desktop via mss primary, falling back to ImageGrab if unavailable."""
    ensure_dpi_awareness()
    if not force_fallback:
        try:
            with mss.MSS() as sct:
                mon = sct.monitors[0]
                raw = sct.grab(mon)
                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                rect = Rect(
                    left=int(mon["left"]),
                    top=int(mon["top"]),
                    right=int(mon["left"]) + int(mon["width"]),
                    bottom=int(mon["top"]) + int(mon["height"]),
                )
                return img, rect, "mss"
        except Exception as exc:
            logger.warning("Primary mss capture failed (%s); using ImageGrab fallback.", exc)
    else:
        logger.info("Primary capture forced off; using ImageGrab fallback.")

    img = ImageGrab.grab(all_screens=True).convert("RGB")
    user32 = ctypes.windll.user32
    vx = user32.GetSystemMetrics(76)
    vy = user32.GetSystemMetrics(77)
    vw = user32.GetSystemMetrics(78)
    vh = user32.GetSystemMetrics(79)
    rect = Rect(left=vx, top=vy, right=vx + vw, bottom=vy + vh)
    return img, rect, "imagegrab_fallback"


def capture_window(hwnd: int) -> Tuple[Image.Image, Rect]:
    """Capture only the bounding rectangle of a single Windows HWND."""
    ensure_dpi_awareness()
    wr = wintypes.RECT()
    # DWMWA_EXTENDED_FRAME_BOUNDS = 9 gives tight visible borders without drop shadows
    hr = ctypes.windll.dwmapi.DwmGetWindowAttribute(
        ctypes.c_void_p(hwnd),
        ctypes.c_uint(9),
        ctypes.byref(wr),
        ctypes.sizeof(wr),
    )
    if hr != 0:
        ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(wr))

    win_rect = Rect(left=wr.left, top=wr.top, right=wr.right, bottom=wr.bottom)
    with mss.MSS() as sct:
        mon = {
            "left": win_rect.left,
            "top": win_rect.top,
            "width": max(1, win_rect.width),
            "height": max(1, win_rect.height),
        }
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        return img, win_rect


def redact_regions(
    image: Image.Image,
    regions: Iterable[Rect],
    screen_rect: Rect,
) -> Image.Image:
    """Black out sensitive regions (e.g., IsPassword fields) on a copy of the screenshot."""
    out = image.copy()
    draw = ImageDraw.Draw(out)
    for r in regions:
        x0 = max(0, r.left - screen_rect.left)
        y0 = max(0, r.top - screen_rect.top)
        x1 = min(out.width, r.right - screen_rect.left)
        y1 = min(out.height, r.bottom - screen_rect.top)
        if x1 > x0 and y1 > y0:
            draw.rectangle([x0, y0, x1, y1], fill=(0, 0, 0))
    return out


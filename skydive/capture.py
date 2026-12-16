"""DPI-aware screen capture and password-field redaction for Windows."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from typing import Iterable, Tuple

import mss
from PIL import Image, ImageDraw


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
    ensure_dpi_awareness()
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
        return img, rect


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


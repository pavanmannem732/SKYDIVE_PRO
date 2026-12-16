"""Capped Windows UI Automation (UIA) extractor and Set-of-Marks (SoM) annotator."""

from __future__ import annotations

import ctypes
import logging
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

from PIL import Image, ImageDraw, ImageFont

from skydive.capture import Rect, ensure_dpi_awareness, redact_regions

INTERACTIVE_CONTROL_TYPES = {
    "ButtonControl",
    "CheckBoxControl",
    "ComboBoxControl",
    "DocumentControl",
    "EditControl",
    "HyperlinkControl",
    "ListItemControl",
    "MenuBarControl",
    "MenuItemControl",
    "RadioButtonControl",
    "SliderControl",
    "SplitButtonControl",
    "TabItemControl",
    "TreeItemControl",
}


@dataclass
class UIElement:
    """Grounded UI element from Windows UI Automation."""

    element_id: int
    name: str
    control_type: str
    rect: Rect
    automation_id: str
    process_name: str
    window_title: str
    supports_invoke: bool
    supports_value: bool
    control: Any = None  # uiautomation.Control reference (same-thread/live use)

    def to_prompt_line(self) -> str:
        label = self.name.strip() or self.automation_id.strip() or "<unnamed>"
        ctype = self.control_type.replace("Control", "")
        patterns = []
        if self.supports_invoke:
            patterns.append("invoke")
        if self.supports_value:
            patterns.append("value")
        pat_str = f" [{','.join(patterns)}]" if patterns else ""
        return f"[{self.element_id}] {ctype}: {label!r}{pat_str}"


@dataclass
class GroundSnapshot:
    """Complete grounded view of the foreground window for one agent step."""

    window_title: str
    process_name: str
    screen_rect: Rect
    elements: Dict[int, UIElement]
    password_rects: List[Rect]
    raw_image: Image.Image
    annotated_image: Image.Image

    def format_elements_for_prompt(self, limit: int = 80) -> str:
        lines = [
            f"Foreground Window: {self.window_title!r} (process={self.process_name})",
            f"Interactive Elements ({min(len(self.elements), limit)} of {len(self.elements)}):",
        ]
        for eid in sorted(self.elements.keys())[:limit]:
            lines.append(self.elements[eid].to_prompt_line())
        return "\n".join(lines)


def get_window_process_name(hwnd: int) -> str:
    """Return lowercase executable name for a window handle."""
    if not hwnd:
        return "unknown"
    pid = ctypes.c_ulong(0)
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid))
    return _get_process_name(int(pid.value))


def find_window_by_process(process_name: str) -> int:
    """Find the first visible top-level window belonging to process_name."""
    target = process_name.strip().lower()
    found = 0
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _cb(hwnd: int, _lparam: int) -> bool:
        nonlocal found
        if ctypes.windll.user32.IsWindowVisible(hwnd):
            if get_window_process_name(hwnd) == target:
                found = int(hwnd)
                return False
        return True

    ctypes.windll.user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return found


def ensure_target_foreground(target_hwnd: int, target_process: str) -> bool:
    """Ensure target_hwnd (or an owned dialog of target_process) is foreground."""
    if not target_hwnd:
        return True
    user32 = ctypes.windll.user32
    fg = user32.GetForegroundWindow()
    if fg == target_hwnd:
        return True
    # Allow owned dialogs (e.g., Notepad's Save As modal) from the same process
    if fg and get_window_process_name(fg) == target_process.strip().lower():
        return True
    user32.ShowWindow(ctypes.c_void_p(target_hwnd), 9)  # SW_RESTORE
    user32.SetForegroundWindow(ctypes.c_void_p(target_hwnd))
    time.sleep(0.15)
    fg_after = user32.GetForegroundWindow()
    return fg_after == target_hwnd or (
        fg_after != 0 and get_window_process_name(fg_after) == target_process.strip().lower()
    )


def _get_process_name(pid: int) -> str:
    """Resolve process executable name from PID without external dependencies."""
    if pid <= 0:
        return "unknown"
    try:
        import win32api
        import win32con
        import win32process

        handle = win32api.OpenProcess(
            win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ,
            False,
            pid,
        )
        try:
            exe = win32process.GetModuleFileNameEx(handle, 0)
            return exe.rsplit("\\", 1)[-1].lower()
        finally:
            win32api.CloseHandle(handle)
    except Exception:
        return f"pid:{pid}"


def _annotate_som(
    image: Image.Image,
    elements: Dict[int, UIElement],
    screen_rect: Rect,
) -> Image.Image:
    """Draw numbered Set-of-Marks bounding boxes onto a copy of the screenshot."""
    annotated = image.copy()
    draw = ImageDraw.Draw(annotated)
    font = ImageFont.load_default()

    palette = [
        (220, 38, 38),   # red
        (37, 99, 235),   # blue
        (5, 150, 105),   # emerald
        (217, 119, 6),   # amber
        (124, 58, 237),  # violet
    ]

    for eid, elem in elements.items():
        color = palette[eid % len(palette)]
        x0 = max(0, elem.rect.left - screen_rect.left)
        y0 = max(0, elem.rect.top - screen_rect.top)
        x1 = min(annotated.width - 1, elem.rect.right - screen_rect.left)
        y1 = min(annotated.height - 1, elem.rect.bottom - screen_rect.top)
        if x1 <= x0 or y1 <= y0:
            continue

        draw.rectangle([x0, y0, x1, y1], outline=color, width=2)

        tag = str(eid)
        bbox = draw.textbbox((0, 0), tag, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        bx0 = x0
        by0 = max(0, y0 - th - 4)
        bx1 = min(annotated.width - 1, bx0 + tw + 6)
        by1 = by0 + th + 4
        draw.rectangle([bx0, by0, bx1, by1], fill=color)
        draw.text((bx0 + 3, by0 + 2), tag, fill=(255, 255, 255), font=font)

    return annotated


_UIA_CACHE: Dict[Tuple[int, int, int], Tuple[float, str, str, Dict[int, UIElement], List[Rect]]] = {}


def clear_uia_cache() -> None:
    """Clear the cached UIA foreground extraction results."""
    _UIA_CACHE.clear()


def extract_foreground_grounding(
    raw_image: Image.Image,
    screen_rect: Rect,
    max_nodes: int = 120,
    max_depth: int = 8,
    cache_ttl_s: float = 0.0,
) -> GroundSnapshot:
    """Extract capped UIA elements from the foreground window and build SoM image."""
    ensure_dpi_awareness()
    import uiautomation as auto

    fg_hwnd = ctypes.windll.user32.GetForegroundWindow() or 0
    cache_key = (int(fg_hwnd), max_nodes, max_depth)
    now = time.monotonic()

    if cache_ttl_s > 0 and cache_key in _UIA_CACHE:
        ts, cached_title, cached_proc, cached_elems, cached_pw = _UIA_CACHE[cache_key]
        if (now - ts) <= cache_ttl_s:
            logger.info("UIA cache hit for hwnd=%s", fg_hwnd)
            redacted = redact_regions(raw_image, cached_pw, screen_rect)
            annotated = _annotate_som(redacted, cached_elems, screen_rect)
            return GroundSnapshot(
                window_title=cached_title,
                process_name=cached_proc,
                screen_rect=screen_rect,
                elements=cached_elems,
                password_rects=cached_pw,
                raw_image=redacted,
                annotated_image=annotated,
            )

    if cache_ttl_s > 0:
        logger.info("UIA cache refresh for hwnd=%s", fg_hwnd)

    root = None
    if fg_hwnd:
        try:
            root = auto.ControlFromHandle(fg_hwnd)
        except Exception:
            root = None
    if root is None:
        try:
            root = auto.GetRootControl()
        except Exception:
            root = None

    if root is None:
        return GroundSnapshot(
            window_title="",
            process_name="unknown",
            screen_rect=screen_rect,
            elements={},
            password_rects=[],
            raw_image=raw_image,
            annotated_image=raw_image.copy(),
        )

    window_title = ""
    process_name = "unknown"
    try:
        window_title = root.Name or ""
        process_name = _get_process_name(root.ProcessId)
    except Exception:
        pass

    elements: Dict[int, UIElement] = {}
    password_rects: List[Rect] = []
    next_id = 1
    visited = 0

    queue: deque[Tuple[Any, int]] = deque([(root, 0)])
    while queue and visited < max_nodes:
        ctrl, depth = queue.popleft()
        visited += 1

        try:
            is_offscreen = bool(ctrl.IsOffscreen)
        except Exception:
            is_offscreen = False

        try:
            rect_raw = ctrl.BoundingRectangle
            rect = Rect(
                left=int(rect_raw.left),
                top=int(rect_raw.top),
                right=int(rect_raw.right),
                bottom=int(rect_raw.bottom),
            )
        except Exception:
            rect = Rect(0, 0, 0, 0)

        try:
            is_pw = bool(ctrl.IsPassword)
        except Exception:
            is_pw = False

        if is_pw and rect.width > 0 and rect.height > 0:
            password_rects.append(rect)

        try:
            ctype = ctrl.ControlTypeName or ""
            is_enabled = bool(ctrl.IsEnabled)
        except Exception:
            ctype = ""
            is_enabled = True

        if (
            not is_offscreen
            and not is_pw
            and is_enabled
            and rect.width >= 4
            and rect.height >= 4
            and ctype in INTERACTIVE_CONTROL_TYPES
        ):
            supports_invoke = False
            supports_value = False
            try:
                supports_invoke = ctrl.GetPattern(auto.PatternId.InvokePattern) is not None
            except Exception:
                pass
            try:
                supports_value = ctrl.GetPattern(auto.PatternId.ValuePattern) is not None
            except Exception:
                pass

            try:
                name = ctrl.Name or ""
                auto_id = ctrl.AutomationId or ""
            except Exception:
                name = ""
                auto_id = ""

            elements[next_id] = UIElement(
                element_id=next_id,
                name=name,
                control_type=ctype,
                rect=rect,
                automation_id=auto_id,
                process_name=process_name,
                window_title=window_title,
                supports_invoke=supports_invoke,
                supports_value=supports_value,
                control=ctrl,
            )
            next_id += 1

        if depth < max_depth:
            try:
                for child in ctrl.GetChildren():
                    queue.append((child, depth + 1))
            except Exception:
                pass

    if cache_ttl_s > 0:
        _UIA_CACHE[cache_key] = (time.monotonic(), window_title, process_name, elements, password_rects)

    redacted = redact_regions(raw_image, password_rects, screen_rect)
    annotated = _annotate_som(redacted, elements, screen_rect)

    return GroundSnapshot(
        window_title=window_title,
        process_name=process_name,
        screen_rect=screen_rect,
        elements=elements,
        password_rects=password_rects,
        raw_image=redacted,
        annotated_image=annotated,
    )


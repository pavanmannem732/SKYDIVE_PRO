"""Action executor using UIA patterns with VirtualDesk SendInput fallback."""

from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from typing import List, Sequence, Tuple

from skydive.capture import ensure_dpi_awareness
from skydive.uia_grounding import UIElement

# Win32 SendInput constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

VK_MAP = {
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "win": 0x5B,
    "enter": 0x0D,
    "return": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "space": 0x20,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "f4": 0x73,
    "f2": 0x71,
    "f5": 0x74,
}


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


def normalize_virtual_desktop_coords(x: int, y: int) -> Tuple[int, int]:
    """Normalize physical screen (x, y) to 0..65535 across the virtual desktop."""
    ensure_dpi_awareness()
    user32 = ctypes.windll.user32
    vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw = max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
    vh = max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))

    norm_x = int(((x - vx) * 65535) / max(1, vw - 1))
    norm_y = int(((y - vy) * 65535) / max(1, vh - 1))
    return max(0, min(65535, norm_x)), max(0, min(65535, norm_y))


def _send_inputs(inputs: Sequence[INPUT]) -> None:
    if not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    ctypes.windll.user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def send_mouse_click(x: int, y: int, double_click: bool = False) -> None:
    """Move and left-click at physical (x, y) using VirtualDesk SendInput."""
    nx, ny = normalize_virtual_desktop_coords(x, y)
    move = INPUT(
        type=INPUT_MOUSE,
        union=_INPUT_UNION(
            mi=MOUSEINPUT(
                dx=nx,
                dy=ny,
                mouseData=0,
                dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                time=0,
                dwExtraInfo=None,
            )
        ),
    )
    down = INPUT(
        type=INPUT_MOUSE,
        union=_INPUT_UNION(
            mi=MOUSEINPUT(dx=nx, dy=ny, mouseData=0, dwFlags=MOUSEEVENTF_LEFTDOWN, time=0, dwExtraInfo=None)
        ),
    )
    up = INPUT(
        type=INPUT_MOUSE,
        union=_INPUT_UNION(
            mi=MOUSEINPUT(dx=nx, dy=ny, mouseData=0, dwFlags=MOUSEEVENTF_LEFTUP, time=0, dwExtraInfo=None)
        ),
    )
    _send_inputs([move])
    time.sleep(0.02)
    _send_inputs([down])
    time.sleep(0.02)
    _send_inputs([up])
    if double_click:
        time.sleep(0.05)
        _send_inputs([down, up])


def send_text_unicode(text: str, char_delay_s: float = 0.012) -> None:
    """Type arbitrary Unicode text via KEYEVENTF_UNICODE with per-char pacing."""
    for ch in text:
        if ch == "\n":
            _send_inputs(
                [
                    INPUT(
                        type=INPUT_KEYBOARD,
                        union=_INPUT_UNION(
                            ki=KEYBDINPUT(wVk=0x0D, wScan=0, dwFlags=0, time=0, dwExtraInfo=None)
                        ),
                    ),
                    INPUT(
                        type=INPUT_KEYBOARD,
                        union=_INPUT_UNION(
                            ki=KEYBDINPUT(wVk=0x0D, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)
                        ),
                    ),
                ]
            )
        else:
            code = ord(ch)
            _send_inputs(
                [
                    INPUT(
                        type=INPUT_KEYBOARD,
                        union=_INPUT_UNION(
                            ki=KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=None)
                        ),
                    ),
                    INPUT(
                        type=INPUT_KEYBOARD,
                        union=_INPUT_UNION(
                            ki=KEYBDINPUT(
                                wVk=0,
                                wScan=code,
                                dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
                                time=0,
                                dwExtraInfo=None,
                            )
                        ),
                    ),
                ]
            )
        if char_delay_s > 0:
            time.sleep(char_delay_s)


def _resolve_vk(key: str) -> int:
    k = key.strip().lower()
    if k in VK_MAP:
        return VK_MAP[k]
    if len(k) == 1:
        vk = ctypes.windll.user32.VkKeyScanW(ord(k)) & 0xFF
        if vk != 0xFF:
            return vk
    raise ValueError(f"Unsupported key name: {key!r}")


def send_hotkey(keys: Sequence[str]) -> None:
    """Press and release a key combination (e.g. ['ctrl', 's'])."""
    vks = [_resolve_vk(k) for k in keys]
    downs = [
        INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=0, time=0, dwExtraInfo=None)),
        )
        for vk in vks
    ]
    ups = [
        INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=None)
            ),
        )
        for vk in reversed(vks)
    ]
    _send_inputs(downs + ups)


def execute_click_element(element: UIElement, double_click: bool = False) -> str:
    """Click an element using UIA InvokePattern when possible, else SendInput."""
    if not double_click and element.supports_invoke and element.control is not None:
        try:
            pattern = element.control.GetInvokePattern()
            if pattern is not None:
                pattern.Invoke()
                return f"Invoked [{element.element_id}] {element.name!r} via UIA InvokePattern"
        except Exception:
            pass

    cx, cy = element.rect.center
    send_mouse_click(cx, cy, double_click=double_click)
    return f"Clicked [{element.element_id}] {element.name!r} at ({cx}, {cy}) via SendInput"


def execute_set_text(element: UIElement, text: str, replace: bool = True) -> str:
    """Set text using UIA ValuePattern when possible, else focus + SendInput."""
    # File dialogs (Save As / Open) often ignore UIA ValuePattern on Save; use SendInput so EN_CHANGE fires.
    in_file_dialog = (
        element.window_title.strip().lower() in {"save as", "open"}
        or element.name.strip().lower().startswith("file name")
    )
    if replace and not in_file_dialog and element.supports_value and element.control is not None:
        try:
            pattern = element.control.GetValuePattern()
            if pattern is not None:
                pattern.SetValue(text)
                return f"Set text on [{element.element_id}] {element.name!r} via UIA ValuePattern"
        except Exception:
            pass

    cx, cy = element.rect.center
    send_mouse_click(cx, cy)
    time.sleep(0.08)
    if replace:
        send_hotkey(["ctrl", "a"])
        time.sleep(0.05)
    send_text_unicode(text)
    return f"Typed text into [{element.element_id}] {element.name!r} via SendInput"


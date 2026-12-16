"""Low-level Windows kill switch (Ctrl+Alt+Shift+K and non-injected mouse override)."""

from __future__ import annotations

import ctypes
import math
import threading
from ctypes import wintypes
from typing import Optional, Tuple

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14

WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_MOUSEMOVE = 0x0200
WM_QUIT = 0x0012

LLKHF_INJECTED = 0x00000010
LLMHF_INJECTED = 0x00000001

VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SHIFT = 0x10
VK_K = 0x4B


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


def is_injected_keyboard_event(flags: int) -> bool:
    """Return True if LLKHF_INJECTED bit is set."""
    return bool(flags & LLKHF_INJECTED)


def is_injected_mouse_event(flags: int) -> bool:
    """Return True if LLMHF_INJECTED bit is set."""
    return bool(flags & LLMHF_INJECTED)


class KillSwitch:
    """Global kill switch that ignores SendInput-injected events."""

    def __init__(self, mouse_drift_px: float = 24.0, enable_mouse_override: bool = True) -> None:
        self._abort_event = threading.Event()
        self._reason: str = ""
        self._mouse_drift_px = mouse_drift_px
        self._enable_mouse_override = enable_mouse_override
        self._anchor_pt: Optional[Tuple[int, int]] = None
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._kb_hook = None
        self._ms_hook = None
        self._kb_proc = None
        self._ms_proc = None

    @property
    def aborted(self) -> bool:
        return self._abort_event.is_set()

    @property
    def reason(self) -> str:
        return self._reason

    def trigger(self, reason: str) -> None:
        self._reason = reason
        self._abort_event.set()

    def reset_mouse_anchor(self) -> None:
        self._anchor_pt = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._abort_event.clear()
        self._reason = ""
        self._anchor_pt = None
        self._thread = threading.Thread(target=self._run_hook_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread_id is not None:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None

    def _run_hook_loop(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()

        HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

        def _kb_callback(nCode: int, wParam: int, lParam: int) -> int:
            if nCode >= 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                info = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not is_injected_keyboard_event(info.flags) and info.vkCode == VK_K:
                    ctrl = user32.GetAsyncKeyState(VK_CONTROL) & 0x8000
                    alt = user32.GetAsyncKeyState(VK_MENU) & 0x8000
                    shift = user32.GetAsyncKeyState(VK_SHIFT) & 0x8000
                    if ctrl and alt and shift:
                        self.trigger("Kill switch hotkey Ctrl+Alt+Shift+K pressed.")
            return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)

        def _ms_callback(nCode: int, wParam: int, lParam: int) -> int:
            if nCode >= 0 and wParam == WM_MOUSEMOVE and self._enable_mouse_override:
                info = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if not is_injected_mouse_event(info.flags):
                    pt = (int(info.pt.x), int(info.pt.y))
                    if self._anchor_pt is None:
                        self._anchor_pt = pt
                    else:
                        dist = math.hypot(pt[0] - self._anchor_pt[0], pt[1] - self._anchor_pt[1])
                        if dist > self._mouse_drift_px:
                            self.trigger(f"User mouse override detected ({dist:.0f}px).")
            return user32.CallNextHookEx(self._ms_hook, nCode, wParam, lParam)

        self._kb_proc = HOOKPROC(_kb_callback)
        self._ms_proc = HOOKPROC(_ms_callback)

        h_mod = kernel32.GetModuleHandleW(None)
        self._kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc, h_mod, 0)
        self._ms_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._ms_proc, h_mod, 0)

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if self._kb_hook:
            user32.UnhookWindowsHookEx(self._kb_hook)
            self._kb_hook = None
        if self._ms_hook:
            user32.UnhookWindowsHookEx(self._ms_hook)
            self._ms_hook = None


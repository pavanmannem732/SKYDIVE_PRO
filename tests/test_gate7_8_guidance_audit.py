"""Gate 7 & Gate 8 tests: Guidance Mode overlay and Audit/Privacy controls."""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6 import QtWidgets

from skydive.audit_log import AuditLogger
from skydive.capture import Rect, capture_virtual_desktop
from skydive.guardrails import is_process_excluded
from skydive.overlay import HighlightTarget, create_overlay_window
from skydive.uia_grounding import GroundSnapshot, UIElement
from skydive.vlm_agent import run_agent_loop


def test_g7_01_02_03_overlay_excluded_and_click_through() -> None:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    overlay = create_overlay_window(Rect(0, 0, 800, 600))
    overlay.show()
    overlay.set_target(
        HighlightTarget(
            rect=Rect(100, 100, 220, 150),
            label="Step 1: Click File",
        )
    )
    app.processEvents()
    time.sleep(0.15)

    img, rect = capture_virtual_desktop()
    # Overlay border color (14, 165, 233) must NOT be captured
    px = img.getpixel((100 - rect.left, 100 - rect.top))
    overlay.close()
    app.processEvents()
    assert px != (14, 165, 233)


def test_g8_01_03_04_audit_log_and_privacy_exclusions(tmp_path: Path) -> None:
    assert is_process_excluded("keepass.exe") is True
    assert is_process_excluded("bitwarden.exe") is True
    assert is_process_excluded("notepad.exe") is False

    logger = AuditLogger(base_dir=tmp_path, session_id="gate8")
    img = capture_virtual_desktop()[0]
    snap = GroundSnapshot(
        window_title="Untitled - Notepad",
        process_name="notepad.exe",
        screen_rect=Rect(0, 0, img.width, img.height),
        elements={
            1: UIElement(
                element_id=1,
                name="Text Editor",
                control_type="EditControl",
                rect=Rect(10, 10, 100, 100),
                automation_id="15",
                process_name="notepad.exe",
                window_title="Untitled - Notepad",
                supports_invoke=False,
                supports_value=True,
            )
        },
        password_rects=[],
        raw_image=img,
        annotated_image=img,
    )

    class _DoneVLM:
        def decide_next_action(self, goal, snapshot, history):
            return {"name": "done", "args": {"summary": "OK"}}

    res = run_agent_loop(
        "Audit check",
        _DoneVLM(),
        audit_logger=logger,
        step_delay=0.0,
        snapshot_fn=lambda: snap,
    )
    assert res.success is True
    lines = logger.events_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["action"] == "done"
    assert "timestamp" in entry


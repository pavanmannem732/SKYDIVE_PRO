"""Day 1 unit and Windows smoke tests for SkyDive."""

from __future__ import annotations

from typing import Any, Dict, List

from PIL import Image

from skydive.capture import Rect, capture_virtual_desktop, redact_regions
from skydive.executor import normalize_virtual_desktop_coords
from skydive.uia_grounding import GroundSnapshot, UIElement, _annotate_som, extract_foreground_grounding
from skydive.vlm_agent import StepRecord, run_agent_loop


def test_redact_regions_masks_pixels() -> None:
    img = Image.new("RGB", (100, 100), color=(255, 255, 255))
    screen = Rect(0, 0, 100, 100)
    pw_rect = Rect(10, 10, 30, 30)
    redacted = redact_regions(img, [pw_rect], screen)
    assert redacted.getpixel((20, 20)) == (0, 0, 0)
    assert redacted.getpixel((5, 5)) == (255, 255, 255)


def test_capture_virtual_desktop_smoke() -> None:
    img, rect = capture_virtual_desktop()
    assert img.width > 0 and img.height > 0
    assert rect.width == img.width and rect.height == img.height


def test_extract_foreground_grounding_smoke() -> None:
    img, rect = capture_virtual_desktop()
    snap = extract_foreground_grounding(img, rect, max_nodes=40, max_depth=4)
    assert snap.annotated_image.size == img.size
    assert isinstance(snap.elements, dict)


def test_normalize_virtual_desktop_coords_bounds() -> None:
    nx0, ny0 = normalize_virtual_desktop_coords(0, 0)
    assert 0 <= nx0 <= 65535
    assert 0 <= ny0 <= 65535


def test_som_annotation_draws_boxes() -> None:
    img = Image.new("RGB", (200, 200), color=(255, 255, 255))
    screen = Rect(0, 0, 200, 200)
    elems = {
        1: UIElement(
            element_id=1,
            name="Save",
            control_type="ButtonControl",
            rect=Rect(20, 30, 80, 60),
            automation_id="btnSave",
            process_name="notepad.exe",
            window_title="Untitled - Notepad",
            supports_invoke=True,
            supports_value=False,
        )
    }
    annotated = _annotate_som(img, elems, screen)
    # Border pixel should no longer be pure white
    assert annotated.getpixel((20, 30)) != (255, 255, 255)


class _MockVLM:
    def __init__(self, actions: List[Dict[str, Any]]) -> None:
        self._actions = list(actions)
        self._idx = 0

    def decide_next_action(
        self,
        goal: str,
        snapshot: GroundSnapshot,
        history: List[StepRecord],
    ) -> Dict[str, Any]:
        act = self._actions[self._idx]
        self._idx = min(self._idx + 1, len(self._actions) - 1)
        return act


def _dummy_snapshot() -> GroundSnapshot:
    img = Image.new("RGB", (200, 200), color=(240, 240, 240))
    return GroundSnapshot(
        window_title="Untitled - Notepad",
        process_name="notepad.exe",
        screen_rect=Rect(0, 0, 200, 200),
        elements={
            1: UIElement(
                element_id=1,
                name="Text Editor",
                control_type="EditControl",
                rect=Rect(10, 10, 190, 190),
                automation_id="15",
                process_name="notepad.exe",
                window_title="Untitled - Notepad",
                supports_invoke=False,
                supports_value=True,
                control=None,
            )
        },
        password_rects=[],
        raw_image=img,
        annotated_image=img,
    )


def test_agent_loop_done_and_abort() -> None:
    vlm = _MockVLM([{"name": "done", "args": {"summary": "Saved file."}}])
    res = run_agent_loop("Save note", vlm, snapshot_fn=_dummy_snapshot, step_delay=0.0)
    assert res.success is True
    assert res.summary == "Saved file."
    assert len(res.steps) == 1

    aborted = run_agent_loop(
        "Save note",
        vlm,
        snapshot_fn=_dummy_snapshot,
        should_abort=lambda: True,
    )
    assert aborted.success is False
    assert "Aborted" in aborted.summary


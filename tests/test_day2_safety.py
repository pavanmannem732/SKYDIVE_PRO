"""Unit tests for guardrails, verifier, kill switch, overlay, and audit log."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from PIL import Image, ImageDraw

from skydive.audit_log import AuditLogger
from skydive.capture import Rect
from skydive.guardrails import evaluate_action_policy
from skydive.kill_switch import (
    LLKHF_INJECTED,
    LLMHF_INJECTED,
    is_injected_keyboard_event,
    is_injected_mouse_event,
)
from skydive.overlay import HighlightTarget
from skydive.uia_grounding import GroundSnapshot, UIElement
from skydive.verifier import compute_image_diff_ratio, verify_step
from skydive.vlm_agent import StepRecord, run_agent_loop


def _make_snapshot(
    process_name: str = "notepad.exe",
    window_title: str = "Untitled - Notepad",
    elem_name: str = "Text Editor",
    color: tuple[int, int, int] = (240, 240, 240),
) -> GroundSnapshot:
    img = Image.new("RGB", (200, 200), color=color)
    return GroundSnapshot(
        window_title=window_title,
        process_name=process_name,
        screen_rect=Rect(0, 0, 200, 200),
        elements={
            1: UIElement(
                element_id=1,
                name=elem_name,
                control_type="ButtonControl",
                rect=Rect(20, 20, 100, 60),
                automation_id="btn1",
                process_name=process_name,
                window_title=window_title,
                supports_invoke=False,
                supports_value=False,
                control=None,
            )
        },
        password_rects=[],
        raw_image=img,
        annotated_image=img,
    )


def test_allowlist_and_privacy_exclusions() -> None:
    d_pw = evaluate_action_policy("click_element", "keepass.exe", "KeePass")
    assert d_pw.allowed is False
    assert "privacy exclusion" in d_pw.reason

    d_unk = evaluate_action_policy("click_element", "powershell.exe", "PowerShell")
    assert d_unk.allowed is False
    assert "allowed app list" in d_unk.reason

    d_ok = evaluate_action_policy("click_element", "explorer.exe", "Downloads")
    assert d_ok.allowed is True
    assert d_ok.requires_confirmation is False


def test_sensitive_action_confirmation() -> None:
    snap = _make_snapshot(process_name="explorer.exe", elem_name="Delete File")
    d = evaluate_action_policy("click_element", "explorer.exe", "Downloads", element=snap.elements[1])
    assert d.allowed is True
    assert d.requires_confirmation is True

    d_hotkey = evaluate_action_policy("press_keys", "notepad.exe", "Notepad", keys=["ctrl", "shift", "s"])
    assert d_hotkey.allowed is True
    assert d_hotkey.requires_confirmation is True


def test_injected_flags_detection() -> None:
    assert is_injected_keyboard_event(LLKHF_INJECTED) is True
    assert is_injected_keyboard_event(0) is False
    assert is_injected_mouse_event(LLMHF_INJECTED) is True
    assert is_injected_mouse_event(0) is False


def test_verifier_diff_and_repeat_block() -> None:
    s1 = _make_snapshot(color=(240, 240, 240))
    s2 = _make_snapshot(color=(240, 240, 240))
    assert compute_image_diff_ratio(s1.raw_image, s2.raw_image) == 0.0
    v_same = verify_step(s1, s2, "click_element")
    assert v_same.changed is False

    img_changed = s2.raw_image.copy()
    ImageDraw.Draw(img_changed).rectangle([10, 10, 150, 150], fill=(10, 10, 10))
    s3 = GroundSnapshot(
        window_title=s2.window_title,
        process_name=s2.process_name,
        screen_rect=s2.screen_rect,
        elements=s2.elements,
        password_rects=[],
        raw_image=img_changed,
        annotated_image=img_changed,
    )
    v_diff = verify_step(s1, s3, "click_element")
    assert v_diff.changed is True


class _RepeatVLM:
    def decide_next_action(
        self, goal: str, snapshot: GroundSnapshot, history: List[StepRecord]
    ) -> Dict[str, Any]:
        return {"name": "press_keys", "args": {"keys": ["tab"]}}


def test_step_cap_and_repeat_guard() -> None:
    res = run_agent_loop(
        "Test cap",
        _RepeatVLM(),
        max_steps=3,
        step_delay=0.0,
        snapshot_fn=lambda: _make_snapshot(),
    )
    assert res.success is False
    assert "max_steps=3" in res.summary
    assert any("Blocked repeat" in s.result for s in res.steps)


def test_guidance_mode_highlights_without_clicking(tmp_path: Path) -> None:
    highlights: List[HighlightTarget] = []

    class _GuideVLM:
        def __init__(self) -> None:
            self.n = 0

        def decide_next_action(
            self, goal: str, snapshot: GroundSnapshot, history: List[StepRecord]
        ) -> Dict[str, Any]:
            self.n += 1
            if self.n == 1:
                return {"name": "click_element", "args": {"element_id": 1}}
            return {"name": "done", "args": {"summary": "Guided."}}

    logger = AuditLogger(base_dir=tmp_path)
    res = run_agent_loop(
        "Show me the button",
        _GuideVLM(),
        mode="guidance",
        step_delay=0.0,
        on_highlight=highlights.append,
        audit_logger=logger,
        snapshot_fn=lambda: _make_snapshot(),
    )
    assert res.success is True
    assert len(highlights) == 1
    assert "Step 1" in highlights[0].label
    assert logger.events_path.exists()
    assert (logger.session_dir / "step_01.png").exists()


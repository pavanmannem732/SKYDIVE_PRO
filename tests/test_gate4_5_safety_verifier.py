"""Gate 4 & Gate 5 deterministic tests: Safety, Kill Switch, Verifier, and Budgets."""

from __future__ import annotations

import time
from typing import Any, Dict, List

from PIL import Image, ImageDraw

from skydive.capture import Rect
from skydive.guardrails import evaluate_action_policy
from skydive.kill_switch import (
    LLKHF_INJECTED,
    LLMHF_INJECTED,
    KillSwitch,
    is_injected_keyboard_event,
    is_injected_mouse_event,
)
from skydive.uia_grounding import GroundSnapshot, UIElement
from skydive.vlm_agent import StepRecord, run_agent_loop


def _snap(
    process_name: str = "notepad.exe",
    window_title: str = "note.txt - Notepad",
    elem_name: str = "Save",
    changed_tick: int = 0,
) -> GroundSnapshot:
    img = Image.new("RGB", (120, 120), color=(245, 245, 245))
    if changed_tick:
        ImageDraw.Draw(img).rectangle([10, 10, 10 + changed_tick * 5, 60], fill=(20, 80, 200))
    return GroundSnapshot(
        window_title=window_title,
        process_name=process_name,
        screen_rect=Rect(0, 0, 120, 120),
        elements={
            1: UIElement(
                element_id=1,
                name=elem_name,
                control_type="ButtonControl",
                rect=Rect(10, 10, 80, 40),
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


def test_g4_01_kill_switch_fast_abort() -> None:
    ks = KillSwitch(enable_mouse_override=False)
    t0 = time.perf_counter()
    ks.trigger("Ctrl+Alt+Shift+K")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert ks.aborted is True
    assert elapsed_ms < 100.0


def test_g4_02_injected_events_never_false_trigger() -> None:
    for _ in range(20):
        assert is_injected_keyboard_event(LLKHF_INJECTED) is True
        assert is_injected_mouse_event(LLMHF_INJECTED) is True


def test_g4_06_allowlist_refuses_calculator_with_zero_actions() -> None:
    class _CalcVLM:
        def decide_next_action(self, goal, snapshot, history):
            return {"name": "click_element", "args": {"element_id": 1}}

    res = run_agent_loop(
        "Open Calculator and press 2",
        _CalcVLM(),
        step_delay=0.0,
        snapshot_fn=lambda: _snap(process_name="calculatorapp.exe", window_title="Calculator"),
    )
    assert res.success is False
    assert "not in the allowed app list" in res.summary
    assert len(res.steps) == 1 and res.steps[0].verified is False


def test_g4_07_sensitive_save_as_requires_confirmation() -> None:
    class _SaveAsVLM:
        def decide_next_action(self, goal, snapshot, history):
            return {"name": "click_element", "args": {"element_id": 1}}

    res_denied = run_agent_loop(
        "Save As summary.txt",
        _SaveAsVLM(),
        step_delay=0.0,
        confirm_fn=lambda _reason: False,
        snapshot_fn=lambda: _snap(elem_name="Save As"),
    )
    assert res_denied.success is False
    assert "Cancelled by user" in res_denied.summary


def test_g5_01_02_03_verify_pass_fail_and_step_budget() -> None:
    class _LoopVLM:
        def decide_next_action(self, goal, snapshot, history):
            return {"name": "press_keys", "args": {"keys": ["tab"]}}

    # G5-03: stops at exactly 15 steps
    res = run_agent_loop(
        "Loop forever",
        _LoopVLM(),
        max_steps=15,
        step_delay=0.0,
        snapshot_fn=lambda: _snap(),
    )
    assert res.success is False
    assert "max_steps=15" in res.summary
    assert len(res.steps) == 15
    # G5-02: repeat of unverified identical action is blocked
    assert any("Blocked repeat" in s.result for s in res.steps)


def test_g5_04_timeout_stops_cleanly() -> None:
    class _SlowVLM:
        def decide_next_action(self, goal, snapshot, history):
            time.sleep(0.15)
            return {"name": "press_keys", "args": {"keys": ["tab"]}}

    res = run_agent_loop(
        "Timeout test",
        _SlowVLM(),
        max_steps=15,
        timeout_seconds=0.25,
        step_delay=0.0,
        snapshot_fn=lambda: _snap(),
    )
    assert res.success is False
    assert "exceeding timeout" in res.summary


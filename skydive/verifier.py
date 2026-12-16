"""Post-action state verification, screenshot diffing, and loop prevention."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from PIL import Image, ImageChops

from skydive.uia_grounding import GroundSnapshot


def compute_image_diff_ratio(before: Image.Image, after: Image.Image) -> float:
    """Return normalized mean pixel difference [0.0, 1.0] between two screenshots."""
    b = before.convert("RGB")
    a = after.convert("RGB")
    if b.size != a.size:
        a = a.resize(b.size, Image.Resampling.BILINEAR)
    diff = ImageChops.difference(b, a)
    hist = diff.histogram()
    # histogram has 256*3 bins; compute mean channel delta / 255
    total_pixels = b.width * b.height * 3
    if total_pixels == 0:
        return 0.0
    weighted_sum = sum((i % 256) * count for i, count in enumerate(hist))
    return weighted_sum / (total_pixels * 255.0)


@dataclass(frozen=True)
class VerificationResult:
    """Outcome of verifying a single executed step."""

    changed: bool
    diff_ratio: float
    note: str


def action_signature(name: str, args: Dict[str, Any]) -> Tuple[Any, ...]:
    """Canonical signature to detect identical repeated actions."""
    if name == "click_element":
        return (name, args.get("element_id"), bool(args.get("double_click", False)))
    if name == "set_text":
        return (name, args.get("element_id"), str(args.get("text", "")))
    if name == "press_keys":
        return (name, tuple(str(k).lower() for k in args.get("keys", [])))
    return (name,)


def verify_step(
    before: GroundSnapshot,
    after: GroundSnapshot,
    action_name: str,
    diff_threshold: float = 0.0005,
) -> VerificationResult:
    """Verify whether the UI changed after an action via UIA metadata or pixel diff."""
    title_changed = before.window_title != after.window_title
    proc_changed = before.process_name != after.process_name
    elem_count_changed = len(before.elements) != len(after.elements)
    diff_ratio = compute_image_diff_ratio(before.raw_image, after.raw_image)

    changed = title_changed or proc_changed or elem_count_changed or (diff_ratio >= diff_threshold)
    if changed:
        reasons = []
        if title_changed:
            reasons.append(f"window={after.window_title!r}")
        if proc_changed:
            reasons.append(f"process={after.process_name}")
        if elem_count_changed:
            reasons.append(f"elements={len(before.elements)}->{len(after.elements)}")
        if diff_ratio >= diff_threshold:
            reasons.append(f"diff={diff_ratio:.4f}")
        return VerificationResult(changed=True, diff_ratio=diff_ratio, note=f"Verified ({', '.join(reasons)})")

    return VerificationResult(
        changed=False,
        diff_ratio=diff_ratio,
        note=(
            f"No visible or UIA change after {action_name}. "
            "Do not blindly repeat the same input; inspect the new frame."
        ),
    )


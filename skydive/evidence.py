"""Structured evidence writer for Gated Test Plan (results/<gate>/<testID>/)."""

from __future__ import annotations

import ctypes
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


def write_test_evidence(
    gate: str,
    test_id: str,
    passed: bool,
    criteria: Dict[str, Any],
    log_lines: List[str],
    base_dir: Path | str = "results",
) -> Path:
    """Write result.json, log.txt, and environment.txt under results/<gate>/<testID>/."""
    out_dir = Path(base_dir) / gate / test_id
    out_dir.mkdir(parents=True, exist_ok=True)

    result_payload = {
        "gate": gate,
        "test_id": test_id,
        "passed": passed,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "criteria": criteria,
    }
    (out_dir / "result.json").write_text(
        json.dumps(result_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (out_dir / "log.txt").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    user32 = ctypes.windll.user32
    dpi = user32.GetDpiForSystem()
    env_lines = [
        f"Windows: {platform.platform()}",
        f"Build: {platform.version()}",
        f"Primary DPI: {dpi} ({round(dpi / 96 * 100)}%)",
        f"Virtual Desktop: {user32.GetSystemMetrics(76)}, {user32.GetSystemMetrics(77)}, "
        f"{user32.GetSystemMetrics(78)}x{user32.GetSystemMetrics(79)}",
    ]
    (out_dir / "environment.txt").write_text("\n".join(env_lines) + "\n", encoding="utf-8")
    return out_dir


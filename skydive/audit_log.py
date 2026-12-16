"""Local audit logger storing every step, decision, and screenshot."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from PIL import Image


class AuditLogger:
    """Writes per-session JSONL action records and PNG screenshots."""

    def __init__(self, base_dir: Path | str = "audit_logs", session_id: Optional[str] = None) -> None:
        ts = session_id or datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        self.session_dir = Path(base_dir) / ts
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.session_dir / "events.jsonl"

    def log_step(
        self,
        step: int,
        action: str,
        args: Dict[str, Any],
        result: str,
        window_title: str,
        process_name: str,
        verified: Optional[bool] = None,
        image: Optional[Image.Image] = None,
    ) -> None:
        screenshot_name: Optional[str] = None
        if image is not None:
            screenshot_name = f"step_{step:02d}.png"
            image.save(self.session_dir / screenshot_name, format="PNG")

        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "step": step,
            "action": action,
            "args": args,
            "result": result,
            "window_title": window_title,
            "process_name": process_name,
            "verified": verified,
            "screenshot": screenshot_name,
        }
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


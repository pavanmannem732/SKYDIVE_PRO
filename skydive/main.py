"""CLI entry point for SkyDive for Windows."""

from __future__ import annotations

import argparse
import os
import subprocess
import time

from dotenv import load_dotenv

from skydive.audit_log import AuditLogger
from skydive.kill_switch import KillSwitch
from skydive.uia_grounding import find_window_by_process
from skydive.vlm_agent import GeminiVLMClient, run_agent_loop


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="SkyDive for Windows — Computer-Use Agent")
    parser.add_argument("goal", help="Natural-language instruction for the agent")
    parser.add_argument("--mode", choices=["action", "guidance"], default="action")
    parser.add_argument("--launch-notepad", action="store_true", help="Launch Notepad before starting")
    parser.add_argument("--launch-explorer", action="store_true", help="Launch File Explorer before starting")
    parser.add_argument("--launch-settings", action="store_true", help="Launch Windows Settings before starting")
    parser.add_argument("--max-steps", type=int, default=15, help="Maximum agent steps")
    parser.add_argument("--timeout", type=float, default=90.0, help="Task timeout in seconds")
    parser.add_argument("--audit-dir", default="audit_logs", help="Directory for action/screenshot audit logs")
    parser.add_argument("--no-kill-switch", action="store_true", help="Disable global kill switch hooks")
    args = parser.parse_args()

    target_hwnd = None
    target_process = None
    if args.launch_notepad:
        subprocess.Popen(["notepad.exe"])
        time.sleep(1.2)
        target_process = "notepad.exe"
        target_hwnd = find_window_by_process("notepad.exe")
    elif args.launch_explorer:
        subprocess.Popen(["explorer.exe"])
        time.sleep(1.2)
        target_process = "explorer.exe"
        target_hwnd = find_window_by_process("explorer.exe")
    elif args.launch_settings:
        os.startfile("ms-settings:")
        time.sleep(1.5)
        target_process = "applicationframehost.exe"
        target_hwnd = find_window_by_process("applicationframehost.exe")

    if not os.environ.get("GEMINI_API_KEY"):
        print("Error: GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")
        return 1

    kill_switch = None if args.no_kill_switch else KillSwitch()
    if kill_switch:
        kill_switch.start()

    try:
        client = GeminiVLMClient()
        logger = AuditLogger(base_dir=args.audit_dir)
        result = run_agent_loop(
            goal=args.goal,
            vlm_client=client,
            max_steps=args.max_steps,
            timeout_seconds=args.timeout,
            mode=args.mode,
            audit_logger=logger,
            should_abort=(lambda: kill_switch.aborted) if kill_switch else None,
            target_hwnd=target_hwnd,
            target_process=target_process,
        )
    finally:
        if kill_switch:
            kill_switch.stop()

    print(f"\nSuccess: {result.success}")
    print(f"Summary: {result.summary}")
    for s in result.steps:
        print(f"  [{s.step}] ({s.process_name}) {s.action}({s.args}) -> {s.result}")
    return 0 if result.success else 2


if __name__ == "__main__":
    raise SystemExit(main())

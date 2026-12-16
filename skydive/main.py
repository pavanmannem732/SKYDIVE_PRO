"""CLI entry point for SkyDive for Windows (Day 1)."""

from __future__ import annotations

import argparse
import os
import subprocess
import time

from dotenv import load_dotenv

from skydive.vlm_agent import GeminiVLMClient, run_agent_loop


def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="SkyDive for Windows — Computer-Use Agent")
    parser.add_argument("goal", help="Natural-language instruction for the agent")
    parser.add_argument("--launch-notepad", action="store_true", help="Launch Notepad before starting")
    parser.add_argument("--max-steps", type=int, default=15, help="Maximum agent steps")
    args = parser.parse_args()

    if args.launch_notepad:
        subprocess.Popen(["notepad.exe"])
        time.sleep(1.2)

    if not os.environ.get("GEMINI_API_KEY"):
        print("Error: GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")
        return 1

    client = GeminiVLMClient()
    result = run_agent_loop(goal=args.goal, vlm_client=client, max_steps=args.max_steps)

    print(f"\nSuccess: {result.success}")
    print(f"Summary: {result.summary}")
    for s in result.steps:
        print(f"  [{s.step}] {s.action}({s.args}) -> {s.result}")
    return 0 if result.success else 2


if __name__ == "__main__":
    raise SystemExit(main())


#!/usr/bin/env python3
"""
Job Radar - SessionStart Missed-Run Catch-Up Hook (Python 3 stdlib only).

Runs quickly (<50ms) when a new agent session opens. Checks ~/.job-radar/state.json:
  - If no scheduled scan is overdue (or the user was already prompted once for this
    missed window), emits `{}` silently.
  - If a scheduled scan was missed while the computer was off/asleep or the app was
    closed, injects a concise prompt-once notice asking the user to confirm whether
    they'd like to run a catch-up scan now.

Supports both Antigravity (`--format antigravity`, default) and Claude Code (`--format claude`).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow importing sibling state_manager.py regardless of CWD
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from state_manager import DEFAULT_STATE_PATH, check_due  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Job Radar SessionStart catch-up hook")
    parser.add_argument("--format", default="antigravity", choices=["antigravity", "claude"])
    parser.add_argument("--state", default=str(DEFAULT_STATE_PATH))
    parser.add_argument("--dry-run", action="store_true", help="Do not mark as prompted")
    args = parser.parse_args()

    # Drain stdin safely (hooks receive JSON metadata on stdin)
    try:
        if not sys.stdin.isatty():
            _ = sys.stdin.read()
    except Exception:
        pass

    try:
        status = check_due(Path(args.state).expanduser(), mark_prompted=not args.dry_run)
    except Exception:
        print("{}")
        return 0

    if not status.get("should_prompt"):
        print("{}")
        return 0

    due_human = status.get("next_due_human") or status.get("next_due_at") or "recently"
    last_run = status.get("last_run_at") or "never"

    agent_instruction = (
        f"Job Radar noticed a missed scheduled scan (was due {due_human}; last completed run: {last_run}). "
        "Wait for the user's message, and at the start or end of your reply briefly mention in 1 sentence that "
        "a scheduled Job Radar scan was missed while their device/app was offline and ask if they want to run a "
        "catch-up scan now. Do NOT run the scan automatically without their confirmation."
    )
    user_banner = (
        f"**Job Radar:** A scheduled scan (due `{due_human}`) was missed while your device or app was offline. "
        f'Reply **"run catch-up Job Radar scan"** whenever you\'d like me to run it.'
    )

    if args.format == "claude":
        payload = {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": agent_instruction,
            }
        }
    else:
        payload = {
            "injectSteps": [
                {
                    "systemMessage": {
                        "systemMessage": agent_instruction,
                        "metadata": {
                            "user_markdown": user_banner,
                        },
                    }
                }
            ]
        }

    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

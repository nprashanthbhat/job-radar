#!/usr/bin/env python3
"""
Job Radar - Local Schedule State & Missed-Run Catch-Up Manager (Python 3 stdlib only).

Tracks schedule cadence, last completed scan time, next due time, and whether
the user has already been prompted for a missed window in ~/.job-radar/state.json.

Usage:
  python3 state_manager.py --set-schedule --cadence weekly --days MON --time 09:00 --timezone Asia/Kolkata
  python3 state_manager.py --record-run
  python3 state_manager.py --check-due [--mark-prompted]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None  # type: ignore

DAY_MAP = {
    "MON": 0, "MONDAY": 0,
    "TUE": 1, "TUESDAY": 1,
    "WED": 2, "WEDNESDAY": 2,
    "THU": 3, "THURSDAY": 3,
    "FRI": 4, "FRIDAY": 4,
    "SAT": 5, "SATURDAY": 5,
    "SUN": 6, "SUNDAY": 6,
}

DEFAULT_STATE_PATH = Path.home() / ".job-radar" / "state.json"


def format_local_human(iso_str: Optional[str]) -> Optional[str]:
    if not iso_str:
        return None
    try:
        parsed = dt.datetime.fromisoformat(iso_str)
        local_dt = parsed.astimezone() if parsed.tzinfo else parsed
        return local_dt.strftime("%a, %d %b %Y at %I:%M %p")
    except Exception:
        return iso_str


def get_tz(tz_name: Optional[str]) -> dt.tzinfo:
    if tz_name and tz_name.lower() != "local" and ZoneInfo is not None:
        try:
            return ZoneInfo(tz_name)
        except Exception:
            pass
    return dt.datetime.now().astimezone().tzinfo or dt.timezone.utc


def now_in_tz(tz_name: Optional[str]) -> dt.datetime:
    return dt.datetime.now(tz=get_tz(tz_name))


def parse_hhmm(time_str: str) -> tuple[int, int]:
    parts = (time_str or "09:00").strip().split(":")
    hour = max(0, min(23, int(parts[0])))
    minute = max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
    return hour, minute


def compute_next_due(
    cadence: str,
    days: List[str],
    time_str: str,
    tz_name: Optional[str],
    reference: Optional[dt.datetime] = None,
) -> dt.datetime:
    ref = reference or now_in_tz(tz_name)
    cad = (cadence or "weekly").lower().strip()
    hour, minute = parse_hhmm(time_str)

    if cad == "hourly":
        nxt = ref.replace(minute=minute, second=0, microsecond=0)
        if nxt <= ref:
            nxt += dt.timedelta(hours=1)
        return nxt

    if cad == "daily":
        nxt = ref.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if nxt <= ref:
            nxt += dt.timedelta(days=1)
        return nxt

    # weekly or biweekly
    target_weekdays = sorted({
        DAY_MAP[d.strip().upper()]
        for d in (days or ["MON"])
        if d.strip().upper() in DAY_MAP
    })
    if not target_weekdays:
        target_weekdays = [0]  # Monday fallback

    for offset in range(0, 8):
        cand_date = (ref + dt.timedelta(days=offset)).date()
        if cand_date.weekday() in target_weekdays:
            cand = ref.replace(
                year=cand_date.year,
                month=cand_date.month,
                day=cand_date.day,
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )
            if cand > ref:
                return cand

    return ref + dt.timedelta(days=7)


def load_state(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(path: Path, state: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def set_schedule(
    path: Path,
    cadence: str,
    days: List[str],
    time_str: str,
    tz_name: Optional[str],
    enabled: bool = True,
) -> Dict[str, Any]:
    state = load_state(path)
    now = now_in_tz(tz_name)
    next_due = compute_next_due(cadence, days, time_str, tz_name, reference=now)
    state.update({
        "enabled": enabled,
        "cadence": cadence.lower().strip(),
        "days": [d.strip().upper() for d in days] if days else ["MON"],
        "time": time_str,
        "timezone": "local",
        "next_due_at": next_due.isoformat(),
        "next_due_human": format_local_human(next_due.isoformat()),
        "last_run_human": format_local_human(state.get("last_run_at")),
        "last_prompted_for_due_at": None,
        "updated_at": now.isoformat(),
    })
    save_state(path, state)
    return state


def record_run(path: Path) -> Dict[str, Any]:
    state = load_state(path)
    tz_name = state.get("timezone")
    now = now_in_tz(tz_name)
    state["last_run_at"] = now.isoformat()
    state["last_run_human"] = format_local_human(state["last_run_at"])
    state["last_prompted_for_due_at"] = None
    if state.get("enabled"):
        next_due = compute_next_due(
            state.get("cadence", "weekly"),
            state.get("days") or ["MON"],
            state.get("time", "09:00"),
            tz_name,
            reference=now,
        )
        state["next_due_at"] = next_due.isoformat()
        state["next_due_human"] = format_local_human(state["next_due_at"])
    state["updated_at"] = now.isoformat()
    save_state(path, state)
    return state


def check_due(path: Path, mark_prompted: bool = False) -> Dict[str, Any]:
    state = load_state(path)
    if not state or not state.get("enabled") or not state.get("next_due_at"):
        return {"enabled": False, "due": False, "should_prompt": False}

    tz_name = state.get("timezone")
    now = now_in_tz(tz_name)
    try:
        due_dt = dt.datetime.fromisoformat(state["next_due_at"])
        if due_dt.tzinfo is None:
            due_dt = due_dt.replace(tzinfo=get_tz(tz_name))
    except Exception:
        return {"enabled": True, "due": False, "should_prompt": False, "error": "Invalid next_due_at"}

    # Allow a small 5-minute grace window so a live scheduled job isn't raced by SessionStart
    is_due = now >= (due_dt + dt.timedelta(minutes=5))
    already_prompted = state.get("last_prompted_for_due_at") == state.get("next_due_at")
    should_prompt = bool(is_due and not already_prompted)

    overdue_hours = round(max(0.0, (now - due_dt).total_seconds() / 3600.0), 1) if is_due else 0.0

    if should_prompt and mark_prompted:
        state["last_prompted_for_due_at"] = state.get("next_due_at")
        state["last_prompted_at"] = now.isoformat()
        save_state(path, state)

    return {
        "enabled": True,
        "due": is_due,
        "should_prompt": should_prompt,
        "already_prompted": already_prompted,
        "next_due_at": state.get("next_due_at"),
        "next_due_human": due_dt.strftime("%a, %d %b %Y at %I:%M %p %Z").strip(),
        "last_run_at": state.get("last_run_at"),
        "overdue_hours": overdue_hours,
        "cadence": state.get("cadence"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Job Radar schedule state manager")
    parser.add_argument("--state", default=str(DEFAULT_STATE_PATH))
    parser.add_argument("--set-schedule", action="store_true")
    parser.add_argument("--cadence", default="weekly", choices=["hourly", "daily", "weekly", "biweekly"])
    parser.add_argument("--days", default="MON", help="Comma-separated weekdays (e.g. MON or MON,THU)")
    parser.add_argument("--time", default="09:00", help="24h HH:MM time (e.g. 09:00)")
    parser.add_argument("--timezone", default=None, help="IANA timezone (e.g. Asia/Kolkata)")
    parser.add_argument("--disable", action="store_true")
    parser.add_argument("--record-run", action="store_true")
    parser.add_argument("--check-due", action="store_true")
    parser.add_argument("--mark-prompted", action="store_true")
    args = parser.parse_args()

    state_path = Path(args.state).expanduser()

    if args.set_schedule:
        days = [d.strip() for d in args.days.split(",") if d.strip()]
        res = set_schedule(
            state_path,
            cadence=args.cadence,
            days=days,
            time_str=args.time,
            tz_name=args.timezone,
            enabled=not args.disable,
        )
        print(json.dumps(res, indent=2))
        return 0

    if args.record_run:
        res = record_run(state_path)
        print(json.dumps(res, indent=2))
        return 0

    if args.check_due:
        res = check_due(state_path, mark_prompted=args.mark_prompted)
        print(json.dumps(res, indent=2))
        return 0

    print(json.dumps(load_state(state_path), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

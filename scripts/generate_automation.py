#!/usr/bin/env python3
"""
Job Radar - Antigravity Automation Config Generator (Python 3 stdlib only).

Reads ~/.job-radar/profile.json, ~/.job-radar/state.json, and industry_presets.json
to generate a complete, permission-accurate Antigravity scheduled automation
(sidecar.json) with:
  - Correct OS Python binary (python on Windows, python3 on macOS/Linux)
  - Explicit read_url(<domain>) and execute_url(<domain>) grants for every target
    company portal in the selected sector + user custom targets (zero wildcards)
  - Proper file:/// URIs and forward-slash absolute paths on all platforms
  - Host IANA timezone for CRON_TZ

Never touches user_config.json or enables the automation automatically.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Set

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_DIR = SCRIPT_DIR.parent
HOME_DATA_DIR = Path.home() / ".job-radar"
PROFILE_PATH = HOME_DATA_DIR / "profile.json"
STATE_PATH = HOME_DATA_DIR / "state.json"
PRESETS_PATH = REPO_DIR / "templates" / "industry_presets.json"

DAY_TO_CRON = {
    "SUN": "0", "MON": "1", "TUE": "2", "WED": "3",
    "THU": "4", "FRI": "5", "SAT": "6",
}


def detect_iana_tz() -> str:
    env_tz = os.environ.get("TZ")
    if env_tz and "/" in env_tz:
        return env_tz
    try:
        lt = Path("/etc/localtime")
        if lt.is_symlink():
            target = str(lt.resolve())
            if "zoneinfo/" in target:
                return target.split("zoneinfo/", 1)[1]
    except Exception:
        pass
    try:
        tzf = Path("/etc/timezone")
        if tzf.exists():
            val = tzf.read_text(encoding="utf-8").strip()
            if val:
                return val
    except Exception:
        pass
    # Windows fallback: map common offset (+05:30 -> Asia/Kolkata) or UTC
    import datetime as dt
    offset = dt.datetime.now().astimezone().utcoffset()
    if offset is not None:
        mins = int(offset.total_seconds() // 60)
        offset_map = {
            330: "Asia/Kolkata",
            0: "Europe/London",
            60: "Europe/Berlin",
            480: "Asia/Singapore",
            -300: "America/New_York",
            -480: "America/Los_Angeles",
        }
        if mins in offset_map:
            return offset_map[mins]
    return "Asia/Kolkata"


def to_posix(p: Path) -> str:
    return str(p.resolve()).replace("\\", "/")


def to_file_uri(p: Path) -> str:
    posix = to_posix(p)
    if not posix.startswith("/"):
        posix = "/" + posix
    return "file://" + posix


def extract_domain(url: str) -> str:
    try:
        host = (urllib.parse.urlparse(url).hostname or "").strip().lower()
        return host
    except Exception:
        return ""


def collect_target_domains(profile: Dict[str, Any], presets: Dict[str, Any]) -> List[str]:
    sector_key = profile.get("sector", "custom")
    sector_data = (presets.get("sectors") or {}).get(sector_key, {})
    domains: Set[str] = set()

    for src in list(sector_data.get("ats_sources") or []) + list(profile.get("custom_ats_sources") or []):
        for key in ("base_url", "url", "api_url"):
            if src.get(key):
                d = extract_domain(src[key])
                if d:
                    domains.add(d)
        stype = src.get("type")
        if stype == "smartrecruiters":
            domains.add("api.smartrecruiters.com")
            domains.add("jobs.smartrecruiters.com")
        elif stype == "greenhouse":
            domains.add("boards-api.greenhouse.io")
            domains.add("boards.greenhouse.io")
        elif stype == "lever":
            domains.add("api.lever.co")
            domains.add("jobs.lever.co")

    for bt in list(sector_data.get("browser_targets") or []) + list(profile.get("custom_browser_targets") or []):
        if bt.get("url"):
            d = extract_domain(bt["url"])
            if d:
                domains.add(d)
        # Also parse any extra URLs mentioned in notes (e.g., pandorum.keka.com)
        for u in re.findall(r"https?://[^\s)\"']+", str(bt.get("notes") or "")):
            d = extract_domain(u)
            if d:
                domains.add(d)

    # Known sibling portal hosts used by biotech presets
    if "careers.zifo.com" in domains:
        domains.add("zq.zifornd.com")
    if "www.biotecnika.org" in domains:
        domains.add("www.linkedin.com")

    return sorted(domains)


def build_cron(cadence: str, days: List[str], time_str: str, tz_name: str) -> str:
    parts = (time_str or "09:00").strip().split(":")
    hh = max(0, min(23, int(parts[0])))
    mm = max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
    cad = (cadence or "weekly").lower().strip()

    if cad == "hourly":
        expr = f"{mm} * * * *"
    elif cad == "daily":
        expr = f"{mm} {hh} * * *"
    else:
        cron_days = sorted({DAY_TO_CRON[d.upper()] for d in (days or ["MON"]) if d.upper() in DAY_TO_CRON})
        day_field = ",".join(cron_days) if cron_days else "1"
        expr = f"{mm} {hh} * * {day_field}"
    return f"CRON_TZ={tz_name} {expr}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Antigravity sidecar.json for Job Radar")
    parser.add_argument("--profile", default=str(PROFILE_PATH))
    parser.add_argument("--state", default=str(STATE_PATH))
    parser.add_argument("--presets", default=str(PRESETS_PATH))
    parser.add_argument("--sidecar-id", default="", help="Optional sidecar ID (default: job-radar-<cadence>)")
    parser.add_argument("--write", action="store_true", help="Write directly to ~/.gemini/config/sidecars/<id>/sidecar.json")
    args = parser.parse_args()

    prof_path = Path(args.profile).expanduser()
    if not prof_path.exists():
        print(f"ERROR: Profile not found at {prof_path}", file=sys.stderr)
        return 2

    profile = json.loads(prof_path.read_text(encoding="utf-8"))
    state = json.loads(Path(args.state).expanduser().read_text(encoding="utf-8")) if Path(args.state).expanduser().exists() else {}
    presets = json.loads(Path(args.presets).expanduser().read_text(encoding="utf-8")) if Path(args.presets).expanduser().exists() else {"sectors": {}}

    cadence = str(state.get("cadence") or "weekly").lower()
    days = state.get("days") or ["MON"]
    time_str = str(state.get("time") or "09:00")
    tz_raw = str(state.get("timezone") or "")
    tz_name = tz_raw if ("/" in tz_raw) else detect_iana_tz()

    is_win = platform.system().lower() == "windows"
    py_cmd = "python" if (is_win and not shutil.which("python3")) else "python3"

    plugin_root = to_posix(REPO_DIR)
    home_jr = to_posix(HOME_DATA_DIR)
    out_dir = Path(profile.get("output_dir") or str(Path.home() / "Documents" / "JobRadar")).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)

    cron_str = build_cron(cadence, days, time_str, tz_name)
    sidecar_id = args.sidecar_id.strip() or f"job-radar-{cadence}"
    prof_name = str(profile.get("profile_name") or "Job Radar").strip()
    display_name = f"Job Radar ({cadence.title()}) - {prof_name}"

    domains = collect_target_domains(profile, presets)
    out_dir_posix = to_posix(out_dir)
    access_grants: List[str] = [
        f"read_file({home_jr})",
        f"write_file({home_jr})",
        f"read_file({plugin_root})",
        f"read_file({out_dir_posix})",
        f"write_file({out_dir_posix})",
        f"command({py_cmd} {plugin_root}/scripts/ats_scanner.py)",
        f"command({py_cmd} {plugin_root}/scripts/dedup.py)",
        f"command({py_cmd} {plugin_root}/scripts/render_pdf.py)",
        f"command({py_cmd} {plugin_root}/scripts/state_manager.py)",
    ]
    for dom in domains:
        access_grants.append(f"read_url({dom})")
        access_grants.append(f"execute_url({dom})")

    prompt = (
        f"Run a Job Radar scan by reading {plugin_root}/skills/job-radar-scan/SKILL.md and executing its "
        f"verified scan workflow using {home_jr}/profile.json. Invoke the Python scripts using the exact "
        f"unquoted commands ({py_cmd} {plugin_root}/scripts/ats_scanner.py, dedup.py, render_pdf.py, state_manager.py) "
        f"so they match pre-approved permissions. Deduplicate via {home_jr}/seen_jobs.db, generate a dated PDF in "
        f"{out_dir_posix}, record the run via {py_cmd} {plugin_root}/scripts/state_manager.py --record-run, "
        f"and include a clickable Apply Link column in your final chat summary table."
    )

    sidecar = {
        "builtin": "schedule",
        "args": [
            cron_str,
            "agentapi",
            "new-conversation",
            "--",
            prompt,
        ],
        "restart_policy": "always",
        "display_name": display_name,
        "description": f"Scheduled {cadence} Job Radar scan at {time_str} ({tz_name}) for {prof_name}.",
        "agent_permissions": {
            "workspace_uris": [to_file_uri(out_dir)],
            "access_grants": access_grants,
        },
    }

    if args.write:
        dest = Path.home() / ".gemini" / "config" / "sidecars" / sidecar_id / "sidecar.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(sidecar, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({
            "written": str(dest),
            "sidecar_id": sidecar_id,
            "display_name": display_name,
            "cron": cron_str,
            "domains_granted": len(domains),
            "python_cmd": py_cmd,
        }, indent=2))
    else:
        print(json.dumps(sidecar, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

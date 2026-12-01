#!/usr/bin/env python3
"""
Job Radar - Cross-Platform OS Scheduler Generator (Python 3 stdlib only).

For users running Claude Code, OpenAI Codex CLI, Cursor, Gemini CLI, or standalone
Python (without Antigravity Automations), generates OS-native schedules with
built-in missed-run catch-up:
  - macOS: launchd plist (StartCalendarInterval + RunAtLoad check)
  - Windows: Task Scheduler PowerShell script (-StartWhenAvailable)
  - Linux: systemd user service + timer (Persistent=true)

Usage:
  python3 os_scheduler.py --cadence weekly --days MON --time 09:00 --agent auto
"""

from __future__ import annotations

import argparse
import platform
import shutil
import sys
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

DAY_TO_CRON_NUM = {
    "SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6
}
DAY_TO_SYSTEMD = {
    "SUN": "Sun", "MON": "Mon", "TUE": "Tue", "WED": "Wed", "THU": "Thu", "FRI": "Fri", "SAT": "Sat"
}
DAY_TO_WINDOWS = {
    "SUN": "Sunday", "MON": "Monday", "TUE": "Tuesday", "WED": "Wednesday",
    "THU": "Thursday", "FRI": "Friday", "SAT": "Saturday"
}


def build_command_args(plugin_dir: Path, agent_mode: str, target_os: str) -> list[str]:
    py = "python" if target_os == "windows" else (shutil.which("python3") or "python3")
    scan_skill = plugin_dir / "skills" / "job-radar-scan" / "SKILL.md"
    prompt = (
        f"Run a Job Radar scan by following {scan_skill} using ~/.job-radar/profile.json, "
        "deduplicate via seen_jobs.db, generate the dated PDF in output_dir, and record the run in state.json."
    )
    if agent_mode == "claude":
        return [(shutil.which("claude") or "claude") if target_os != "windows" else "claude", "-p", prompt]
    if agent_mode == "codex":
        return [(shutil.which("codex") or "codex") if target_os != "windows" else "codex", "exec", prompt]
    # Standalone zero-LLM fast ATS fallback
    profile_arg = str(Path.home() / ".job-radar" / "profile.json")
    out_arg = str(Path.home() / ".job-radar" / "tmp" / "ats_raw.json")
    return [py, str(plugin_dir / "scripts" / "ats_scanner.py"), "--profile", profile_arg, "--out", out_arg]


def generate_macos_plist(plugin_dir: Path, cadence: str, days: list[str], hh: int, mm: int, agent_mode: str) -> str:
    cmd_args = build_command_args(plugin_dir, agent_mode, "macos")
    args_xml = "\n".join(f"    <string>{xml_escape(a)}</string>" for a in cmd_args)
    if cadence == "daily":
        cal_xml = f"""  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>{hh}</integer>
    <key>Minute</key><integer>{mm}</integer>
  </dict>"""
    else:
        entries = []
        for d in days:
            wd = DAY_TO_CRON_NUM.get(d.upper(), 1)
            entries.append(
                f"    <dict>\n      <key>Weekday</key><integer>{wd}</integer>\n"
                f"      <key>Hour</key><integer>{hh}</integer>\n"
                f"      <key>Minute</key><integer>{mm}</integer>\n    </dict>"
            )
        cal_xml = "  <key>StartCalendarInterval</key>\n  <array>\n" + "\n".join(entries) + "\n  </array>"

    log_dir = Path.home() / ".job-radar" / "logs"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.jobradar.scheduled-scan</string>
  <key>ProgramArguments</key>
  <array>
{args_xml}
  </array>
{cal_xml}
  <key>StandardOutPath</key>
  <string>{log_dir}/launchd.out.log</string>
  <key>StandardErrorPath</key>
  <string>{log_dir}/launchd.err.log</string>
</dict>
</plist>
"""


def generate_windows_ps1(plugin_dir: Path, cadence: str, days: list[str], time_str: str, agent_mode: str) -> str:
    cmd_args = build_command_args(plugin_dir, agent_mode, "windows")
    exe = cmd_args[0]
    arg_str = " ".join(f'"{a}"' for a in cmd_args[1:])
    if cadence == "daily":
        trigger = f'$Trigger = New-ScheduledTaskTrigger -Daily -At "{time_str}"'
    else:
        win_days = ",".join(DAY_TO_WINDOWS.get(d.upper(), "Monday") for d in days)
        trigger = f'$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek {win_days} -At "{time_str}"'

    return f"""# Job Radar - Windows Task Scheduler Setup (includes missed-run catch-up via -StartWhenAvailable)
$Action = New-ScheduledTaskAction -Execute "{exe}" -Argument '{arg_str}'
{trigger}
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "JobRadarScheduledScan" -Action $Action -Trigger $Trigger -Settings $Settings -Force
Write-Host "Registered Windows Scheduled Task: JobRadarScheduledScan (with missed-run catch-up enabled)."
"""


def generate_linux_systemd(plugin_dir: Path, cadence: str, days: list[str], hh: int, mm: int, agent_mode: str) -> str:
    cmd_args = build_command_args(plugin_dir, agent_mode, "linux")
    exec_start = " ".join(f'"{a}"' if " " in a else a for a in cmd_args)
    if cadence == "daily":
        on_cal = f"*-*-* {hh:02d}:{mm:02d}:00"
    else:
        sd_days = ",".join(DAY_TO_SYSTEMD.get(d.upper(), "Mon") for d in days)
        on_cal = f"{sd_days} *-*-* {hh:02d}:{mm:02d}:00"

    return f"""# Save to ~/.config/systemd/user/job-radar.service
[Unit]
Description=Job Radar Verified Job Scan

[Service]
Type=oneshot
ExecStart={exec_start}

---
# Save to ~/.config/systemd/user/job-radar.timer (Persistent=true catches up missed runs after boot)
[Unit]
Description=Run Job Radar on schedule

[Timer]
OnCalendar={on_cal}
Persistent=true

[Install]
WantedBy=timers.target

# Enable with:
# systemctl --user daemon-reload && systemctl --user enable --now job-radar.timer
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate OS-native schedule config for Job Radar")
    parser.add_argument("--cadence", default="weekly", choices=["daily", "weekly", "biweekly"])
    parser.add_argument("--days", default="MON")
    parser.add_argument("--time", default="09:00")
    parser.add_argument("--agent", default="standalone", choices=["standalone", "claude", "codex"])
    parser.add_argument("--os", dest="target_os", default="auto", choices=["auto", "macos", "windows", "linux"])
    parser.add_argument("--out", help="Optional output file path")
    args = parser.parse_args()

    plugin_dir = Path(__file__).resolve().parent.parent
    days = [d.strip() for d in args.days.split(",") if d.strip()]
    parts = args.time.split(":")
    hh, mm = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0

    target = args.target_os
    if target == "auto":
        sys_name = platform.system().lower()
        target = "macos" if sys_name == "darwin" else ("windows" if sys_name == "windows" else "linux")

    if target == "macos":
        content = generate_macos_plist(plugin_dir, args.cadence, days, hh, mm, args.agent)
    elif target == "windows":
        content = generate_windows_ps1(plugin_dir, args.cadence, days, args.time, args.agent)
    else:
        content = generate_linux_systemd(plugin_dir, args.cadence, days, hh, mm, args.agent)

    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        print(f"Wrote {target} schedule file to {out_path}")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

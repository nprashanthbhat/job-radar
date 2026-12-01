# Job Radar - Agent Instructions (Universal: Antigravity, Claude Code, Codex, Cursor, Gemini CLI)

This repository provides **Job Radar**, a zero-cost, LLM-agnostic verified job finder and shareable PDF generator.

## Available Workflows (Skills)

1. **Visual Web Dashboard (Zero-Dependency Local UI)**:
   - Run `python3 scripts/ui.py` (or `python scripts/ui.py` on Windows) to open a local browser dashboard at `http://127.0.0.1:8765` where users can configure criteria with clicks/sliders/tags, run fast ATS scans, export PDFs, and view saved reports.

2. **Setup / Configure Profile & Schedule**: Read and follow `skills/job-radar-setup/SKILL.md`.
   - Walks the user through selecting industry/sector, skills, degree, experience level, listing age, include/exclude keywords, preferred locations, local PDF output folder, and recurring schedule.
   - Saves settings to `~/.job-radar/profile.json` and schedule state to `~/.job-radar/state.json`.
   - Configures native **Antigravity Automations** when running in Antigravity, or cross-platform **OS scheduling** (`scripts/os_scheduler.py` for macOS `launchd`, Windows Task Scheduler, or Linux `systemd`) when running in Claude Code, Codex, Cursor, or standalone CLI.

2. **Run Verified Job Scan & Export PDF**: Read and follow `skills/job-radar-scan/SKILL.md`.
   - Runs `scripts/ats_scanner.py` (Python 3 stdlib only) to scan public ATS APIs (Workday, SmartRecruiters, Greenhouse, Lever, WordPress/RSS feeds).
   - Verifies non-API company portals and aggregator links using the active agent's browser or web tools.
   - Deduplicates via `scripts/dedup.py` (SQLite `~/.job-radar/seen_jobs.db`), renders a clickable A4 PDF via `scripts/render_pdf.py`, and records the completed run via `scripts/state_manager.py --record-run`.

## Missed-Run Check (For Agents Without Built-In SessionStart Hooks)

If your agent runtime does not automatically run `hooks.json` on startup (e.g., Codex or Cursor), when a user opens this workspace you may optionally run:

```bash
python3 scripts/state_manager.py --check-due --mark-prompted
```

If `should_prompt` is `true`, briefly let the user know a scheduled Job Radar scan was missed while offline and ask if they'd like to run a catch-up scan now (never run without their confirmation).

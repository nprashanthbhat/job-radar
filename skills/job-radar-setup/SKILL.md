---
name: job-radar-setup
description: Interactive setup wizard for Job Radar (works in Antigravity, Claude Code, OpenAI Codex, Cursor, and Gemini CLI). Walks the user through choosing industry/sector, target companies, skills, degree, experience level, listing age, include/exclude keywords, preferred locations, local PDF output folder, and recurring schedule with missed-run catch-up. Use whenever a user wants to set up, configure, or update their Job Radar profile or schedule.
---

# Job Radar — Interactive Setup Wizard (Agent-Agnostic)

Guide the user step by step to configure their personal **Job Radar** profile (`~/.job-radar/profile.json`), record their schedule state (`~/.job-radar/state.json`) for missed-run catch-up, and set up recurring automated scans.

Keep each turn concise and skip any step the user has already answered.

### Locating Job Radar Scripts & Templates
Check for `<job_radar_root>` in this order:
1. Two directories above this `SKILL.md` (`../../`) if `scripts/ats_scanner.py` exists there.
2. `~/.gemini/config/plugins/job-radar` (Antigravity install path).
3. `~/.job-radar/repo` (Claude Code / Codex / Cursor install path).
4. The current workspace root if `scripts/ats_scanner.py` exists there.

Use `python3` on macOS/Linux and `python` (or `python3`) on Windows.

### Optional Visual Web Dashboard (`scripts/ui.py`)
- If the user asks to open the visual UI / dashboard, start `<job_radar_root>/scripts/ui.py` as a background daemon (`python3 "<job_radar_root>/scripts/ui.py"`) and give them the `http://127.0.0.1:8765` link (or open it in the browser).
- If the user **already configured and saved** `~/.job-radar/profile.json` and `~/.job-radar/state.json` via the Web Dashboard and asks to wire up their Antigravity Automation or OS schedule, read `~/.job-radar/profile.json` and `~/.job-radar/state.json` and jump directly to **Step 5**!

---

## Step 1: Industry & Target Companies

Read `<job_radar_root>/templates/industry_presets.json` so you know the available sector keys and labels.

If the user has not yet specified their industry/sector, ask (using your multiple-choice prompt tool if available, otherwise plain text):
- **Question**: `"Which industry or sector preset should Job Radar scan?"`
- **Options**:
  - `(Recommended) Biotech, Biopharma & Life Sciences`
  - `Pharma, Clinical Research & Regulatory`
  - `Software Engineering, Data & AI`
  - `Core Engineering, Hardware & Industrial`
  - `Custom industry (I'll provide target companies or keywords)`

Also ask if there are any **specific target companies or career URLs** they want added on top of the preset.

---

## Step 2: Experience, Degree, Keywords & Locations

Collect any missing details concisely:
1. **Experience Level**: `Fresher / Entry-Level (0–1 yr)`, `Early Career (1–3 yrs)`, `Mid-Level (3–5 yrs)`, or `Any`.
2. **Maximum Listing Age**: `Last 30 days (1 month)`, `Last 14 days`, or `Last 7 days`.
3. **Degree / Qualifications** (e.g., `B.Tech Biotechnology`, `B.Tech CS`, `M.Sc.`), **Include Keywords**, **Exclude Keywords** (noise like `medical coding, sales`), and **Preferred Locations / Remote**.

---

## Step 3: Output Folder & Schedule

1. **PDF Output Folder**: Suggest `~/Documents/JobRadar` (macOS/Linux) or `%USERPROFILE%\Documents\JobRadar` (Windows) and let the user confirm or choose another absolute path.
2. **Schedule Cadence**: `Weekly` (e.g. Monday), `Twice Weekly` (Monday & Thursday), `Daily`, or `On-demand only (no automatic schedule)`.
3. **Time, Day & Timezone**: Confirm the day(s) and time (24h `HH:MM`), and detect the host's IANA timezone (e.g., `Asia/Kolkata`, `America/New_York`, `Europe/London` — never an abbreviation like `IST` or raw offset).

---

## Step 4: Save Profile (`~/.job-radar/profile.json`) & Schedule State (`~/.job-radar/state.json`)

1. Write `~/.job-radar/profile.json` using the user's real absolute home path (never store profiles inside ephemeral workspaces):
   ```json
   {
     "profile_name": "Biotech Engineer Fresher — India",
     "sector": "biotech_life_sciences",
     "degree": "B.Tech / B.E. Biotechnology",
     "experience_level": "fresher",
     "max_age_days": 30,
     "locations": ["India"],
     "include_keywords": ["biotechnology", "bioprocess", "bioinformatics", "molecular biology", "microbiology"],
     "exclude_keywords": ["medical coding", "sales"],
     "output_dir": "/Users/alice/Documents/JobRadar",
     "custom_ats_sources": [],
     "custom_browser_targets": []
   }
   ```
2. Record the schedule in `~/.job-radar/state.json` so missed-run catch-up knows when scans are due:
   ```bash
   python3 "<job_radar_root>/scripts/state_manager.py" \
     --set-schedule \
     --cadence "<weekly|biweekly|daily>" \
     --days "<MON or MON,THU>" \
     --time "<HH:MM>" \
     --timezone "<IANA_ZONE>"
   ```
   *(If the user chose on-demand only, pass `--set-schedule --disable`.)*

---

## Step 5: Configure Recurring Automation (Runtime-Aware)

Check which environment you are running in:

### Path A — Running in Antigravity (Native Antigravity Automations + Missed-Run Prompt Hook)
1. Translate the schedule into `CRON_TZ=<IANA_ZONE> <5-field-cron>` (e.g., `CRON_TZ=Asia/Kolkata 0 9 * * 1`).
2. Choose a clean `sidecar_id` (e.g., `job-radar-weekly`) and clear `display_name` (e.g., `"Job Radar — Weekly Digest"`).
3. Before writing the file, briefly tell the user you are creating the **`<display_name>`** automation (avoid internal `sidecar.json` jargon).
4. Write `~/.gemini/config/sidecars/<sidecar_id>/sidecar.json`:
   ```json
   {
     "builtin": "schedule",
     "args": [
       "CRON_TZ=Asia/Kolkata 0 9 * * 1",
       "agentapi",
       "new-conversation",
       "--",
       "Run a Job Radar scan by reading <job_radar_root>/skills/job-radar-scan/SKILL.md and executing its full hybrid ATS + browser verification workflow using <home>/.job-radar/profile.json. Deduplicate via <home>/.job-radar/seen_jobs.db, generate a dated PDF in output_dir, and record the run via <job_radar_root>/scripts/state_manager.py --record-run."
     ],
     "restart_policy": "always",
     "display_name": "Job Radar — Weekly Digest",
     "description": "Runs scheduled verified Job Radar scans and saves a shareable PDF digest.",
     "agent_permissions": {
       "workspace_uris": [
         "file://<output_dir>"
       ],
       "access_grants": [
         "read_file(<home>/.job-radar)",
         "write_file(<home>/.job-radar)",
         "read_file(<job_radar_root>)",
         "command(python3 <job_radar_root>/scripts/ats_scanner.py)",
         "command(python3 <job_radar_root>/scripts/dedup.py)",
         "command(python3 <job_radar_root>/scripts/render_pdf.py)",
         "command(python3 <job_radar_root>/scripts/state_manager.py)"
       ]
     }
   }
   ```
   - Use **snake_case** field names, `"restart_policy": "always"`, real absolute paths, and **never** use wildcard grants (`command(*)`, `read_file(*)`).
   - **Never** edit `user_config.json` or enable the automation yourself.
5. Tell the user **`<display_name>`** is created, link them to `[Open Automations Dashboard](sidecar://dashboard)` to enable it, mention that missed runs (when the laptop is asleep/off) will automatically prompt them once next time they open Antigravity, and offer a **one-time test run** right now to generate their first PDF and lock in verified permissions.

### Path B — Running in Claude Code, OpenAI Codex, Cursor, or Another Agent
1. Generate the OS-native schedule config (which includes built-in missed-run catch-up via macOS `launchd`, Windows Task Scheduler `-StartWhenAvailable`, or Linux `systemd` `Persistent=true`):
   ```bash
   python3 "<job_radar_root>/scripts/os_scheduler.py" \
     --cadence "<weekly|biweekly|daily>" \
     --days "<MON or MON,THU>" \
     --time "<HH:MM>" \
     --agent "<claude|codex|standalone>"
   ```
2. Show the user the exact 1-command instruction to register the schedule on their OS (and offer to save/register it if they confirm).
3. Offer to run their first test scan right now using `../job-radar-scan/SKILL.md`.

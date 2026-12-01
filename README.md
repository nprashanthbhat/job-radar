# Job Radar - Free, Automated Verified Job Finder

**Job Radar** is a free, open-source assistant plugin that automatically searches official company career portals for fresh, genuine job openings matching **your exact criteria** - and turns them into a clean, shareable **PDF document with clickable Apply links**.

It works with **any major AI coding assistant** (no lock-in to one AI provider):
- **Google Antigravity** (native plugin + built-in Automations + missed-run prompt hook)
- **Claude Code** (native plugin/skills + missed-run prompt hook)
- **OpenAI Codex CLI** (skills + `AGENTS.md` + OS scheduler)
- **Cursor / Gemini CLI** (skills + `AGENTS.md` + OS scheduler)

---

## What Does It Actually Do? (In Plain English)

1. **You set your preferences once** in the clean visual dashboard (or via chat) - e.g., *"Biotech fresher in India looking for roles posted in the last 30 days"*.
2. **It checks real company career portals automatically** (Workday, Phenom, SuccessFactors, SmartRecruiters, Greenhouse, Lever, company career pages, and verified job feeds), automatically filtering out unrelated departments (like Audit, HR, or Sales), expired links, 404 pages, and senior roles.
3. **It ranks openings into Strong Matches and Matches With Notes** and tracks what you've already seen on your computer so every new report badges brand-new openings as **`NEW`**.
4. **It saves a clean, clickable PDF** to a folder on your computer (like `Documents/JobRadar/Job_Openings_2026-11-30.pdf`) that you can read or forward directly to friends, classmates, or placement groups on WhatsApp/Email.
5. **It runs on a schedule (Daily / Weekly)** at **zero charges** - no paid scraping APIs, no servers to rent, and no extra Python packages to install!
6. **Smart Missed-Run Catch-Up:** If your laptop was shut down, asleep, or the app was closed when a scheduled scan was supposed to run, Job Radar notices the next time you open a chat and **asks once** if you'd like to run a catch-up scan.

---

## Before You Start (2-Minute Checklist)

You only need three free things on your computer:

1. **An AI Assistant App:** [Google Antigravity](https://antigravity.google), [Claude Code](https://claude.ai/code), [OpenAI Codex](https://openai.com/codex), or [Cursor](https://cursor.com).
2. **Python 3.9 or newer:**
   - **Check if you already have it:** Open Terminal (Mac/Linux) or PowerShell (Windows) and type `python3 --version` (Mac/Linux) or `python --version` (Windows).
   - **Don't have it?** Download the free installer from [python.org/downloads](https://www.python.org/downloads/). *(Windows users: make sure to check **"Add Python to PATH"** at the bottom of the first installer screen!)*
   - **Zero `pip install` needed:** Job Radar uses only Python's built-in standard library.
3. **Google Chrome, Microsoft Edge, Brave, or Chromium** (almost everyone already has Chrome or Edge - Job Radar uses it silently in the background to turn the report into a clean PDF. If you don't have any of them, it still saves a clean `.html` file you can open in Safari/Firefox and Print, then Save as PDF).

---

## Step 1: Download & Install Job Radar

Choose whichever method feels easiest for you - **Method A needs zero Git knowledge**, and **Method B takes one command**.

### Method A: Easy ZIP Download (No Git Needed!)
1. Go to **[https://github.com/nprashanthbhat/job-radar](https://github.com/nprashanthbhat/job-radar)**.
2. Click the green **`<> Code`** button, then click **`Download ZIP`**.
3. Unzip the downloaded `job-radar-main.zip` folder anywhere (for example, in your `Downloads` folder).
4. Run the included installer once:
   - **On Mac / Linux:** Open **Terminal**, drag the unzipped folder into Terminal after `cd `, and run:
     ```bash
     cd ~/Downloads/job-radar-main
     ./install.sh
     ```
   - **On Windows:** Open the unzipped folder, right-click empty space, then **Open in Terminal** (or PowerShell), and run:
     ```powershell
     powershell -ExecutionPolicy Bypass -File .\install.ps1
     ```

### Method B: One-Command Git Install (Faster if You Have Git)

#### macOS / Linux
```bash
git clone https://github.com/nprashanthbhat/job-radar.git /tmp/job-radar && /tmp/job-radar/install.sh && rm -rf /tmp/job-radar
```

#### Windows (PowerShell)
```powershell
git clone https://github.com/nprashanthbhat/job-radar.git "$env:TEMP\job-radar"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\job-radar\install.ps1"; Remove-Item -Recurse -Force "$env:TEMP\job-radar"
```

> **What does the installer do?**
> It automatically detects which AI apps you have installed (**Antigravity**, **Claude Code**, **Codex**, and/or **Cursor**) and copies Job Radar into the right plugin/skills folder.
> You can also target a specific app explicitly: `./install.sh antigravity`, `./install.sh claude`, `./install.sh codex`, `./install.sh cursor`, or `./install.sh all` (same flags work with `.\install.ps1`).

---

## Step 2: Set Up Your Personal Job Criteria (Choose Visual UI or Chat!)

You can configure Job Radar in **two equally easy ways** - pick whichever you prefer:

### Option A: Visual Web Dashboard (Point & Click - Easiest!)
Ask your AI assistant:
> **`Open the Job Radar visual Web Dashboard`**

*(Or run it yourself from Terminal/PowerShell: `python3 ~/.gemini/config/plugins/job-radar/scripts/ui.py` on Mac/Linux, or `python "$env:USERPROFILE\.gemini\config\plugins\job-radar\scripts\ui.py"` on Windows.)*

Your browser opens a clean local dashboard (`http://127.0.0.1:8765`, 100% private on your computer) with 4 simple tabs:
1. **Job Preferences:** 1-click Quick Start templates (*Biotech Fresher*, *Pharma/Clinical*, *Software Fresher*, *Core Engineering*), how-recent slider, clickable city chips, skill/keyword tags, extra companies to watch, and PDF folder. Every change **auto-saves** automatically - just click **Find Jobs** when ready.
2. **Find Jobs:** Shows a **live progress bar** (company being checked, sites done/remaining, and estimated time left), groups openings into **Strong Matches**, **Matches With Notes**, and **Verified Job Board Leads**, and lets you click **Save as PDF**.
3. **Schedule:** Pick how often, which days, and what time to check using your computer's **local time** (no timezone setup needed), follow the 2-step copy & paste for Antigravity, or expand the optional **Advanced** section for Claude Code, Codex, or your computer's built-in scheduler.
4. **Saved PDFs:** View and open every dated PDF report you've generated with one click.

### Option B: Guided Chat Q&A (Inside Antigravity, Claude, Codex, or Cursor)
Open any chat in your AI app and type:

> **`Set up my automated Job Radar profile and schedule`**

The assistant will walk you through a friendly Q&A asking for:
1. **Industry / Sector** - Pick a built-in preset (**Biotech & Life Sciences**, **Pharma & Clinical**, **Software & AI**, **Core Engineering**) or **Custom**, plus any specific dream companies you want watched.
2. **Experience Level & Degree** - e.g., *Fresher (0-1 yr)*, *Early Career (1-3 yrs)*, *B.Tech Biotechnology*, *B.Tech CS*, *M.Sc.*, etc.
3. **Max Listing Age** - e.g., *Last 30 days*, *Last 14 days*, or *Last 7 days*.
4. **Keywords** - What you **want** (e.g., `bioprocess, upstream, bioinformatics`) and what to **block** (e.g., `medical coding, sales`).
5. **Locations** - e.g., `India`, `Bengaluru, Hyderabad, Remote`, or any country/city.
6. **Where to Save PDFs** - Defaults to `Documents/JobRadar` on your computer.
7. **Schedule** - e.g., *Every Monday at 9:00 AM*, *Twice a week*, *Daily*, or *Manual only*.

Your answers are saved safely on your own computer in `~/.job-radar/profile.json`.

---

## Step 3: Turn On Automation & Run Your First Scan

### If You Use Google Antigravity
1. At the end of setup, the assistant creates your **Job Radar** scheduled automation and asks if you'd like to run a **one-time test scan** right now.
2. **Say Yes** - it runs your first scan, saves your first clickable PDF into `Documents/JobRadar`, and automatically records the exact safe permissions needed for future unattended runs.
3. Click the **Open Automations Dashboard** link shown in chat and flip your **Job Radar** automation switch to **ON**. You're done!

### If You Use Claude Code, OpenAI Codex, or Cursor
1. At the end of setup, the assistant uses `scripts/os_scheduler.py` to generate a native schedule for your computer:
   - **macOS:** `launchd` schedule (automatically runs on wake if your Mac was asleep)
   - **Windows:** Task Scheduler with `-StartWhenAvailable` (automatically runs after wake or boot if a run was missed)
   - **Linux:** `systemd` user timer with `Persistent=true` (automatically catches up after boot)
2. Follow the 1-line command shown by the assistant to enable it - or simply run scans on-demand anytime in chat!

---

## Everyday Commands (Copy & Paste Anytime in Chat)

| What you want to do | Type this in your AI chat |
|---|---|
| Open the visual Web Dashboard | `Open the Job Radar visual Web Dashboard` |
| Run a fresh scan right now | `Run my Job Radar scan now and generate a fresh PDF` |
| Change keywords, cities, or listing age | `Update my Job Radar criteria` |
| Add a new target company | `Add <Company Name> (<careers URL>) to my Job Radar profile` |
| Run a missed catch-up scan | `Run catch-up Job Radar scan` |

---

## What Happens If My Laptop Was Off During a Scheduled Scan?

Local schedules can't run while your computer is completely shut down. Job Radar handles this cleanly:
- Every completed scan saves its timestamp and next scheduled time in `~/.job-radar/state.json`.
- **In Antigravity & Claude Code:** The next time you open a new chat after a missed window, a built-in `SessionStart` hook checks `state.json` in under 50 milliseconds and shows a single, polite prompt asking whether you'd like to run a catch-up scan now.
- It only prompts **once per missed window** (never spamming every chat) and **never runs without your confirmation**.

---

## Where Your Data Lives (100% Private & Local)

Nothing is sent to any third-party Job Radar server. Everything stays on your machine:

| File / Folder | Purpose |
|---|---|
| `~/.job-radar/profile.json` | Your saved search criteria (sector, keywords, locations, output folder) |
| `~/.job-radar/seen_jobs.db` | Local SQLite database remembering past jobs so new ones get a `NEW` badge |
| `~/.job-radar/state.json` | Tracks `last_run_at` and `next_due_at` for missed-run catch-up |
| `~/Documents/JobRadar/` | Default folder where your dated shareable PDFs are saved |

---

## Troubleshooting (Common Questions)

- **"Scheduled Antigravity run says browser/network access was declined":** Unattended Antigravity Automations only allow pre-approved website domains and scripts. Re-run setup (`Set up my automated Job Radar profile and schedule`) with the latest version of Job Radar (it now auto-populates every target website domain and the right Windows/Mac Python command via `scripts/generate_automation.py`), then review permissions in the **Automations** dashboard before toggling it ON.
- **"Command not found: `python3`" (Windows):** Windows usually names Python `python` instead of `python3`. Re-run `.\install.ps1` (it automatically adapts hooks for Windows) or reinstall Python from [python.org](https://www.python.org/downloads/) with **"Add Python to PATH"** checked.
- **"PDF wasn't created - I got an `.html` file instead":** Job Radar couldn't find Chrome, Edge, Brave, or Chromium on your system. You can open the `.html` file in any browser (Safari, Firefox, etc.) and press **Cmd+P / Ctrl+P, then Save as PDF**, or install Chrome/Edge for automatic PDF creation.
- **"Can I customize which companies are scanned for my whole college/team?"** Yes! Fork this repo, add companies to `templates/industry_presets.json`, and share your fork's GitHub link with your classmates or placement group.
- **"How do I run the Python scripts manually without an AI app?"**
  ```bash
  python3 scripts/ats_scanner.py --profile ~/.job-radar/profile.json --out ~/.job-radar/tmp/ats_raw.json
  python3 scripts/dedup.py --input ~/.job-radar/tmp/verified_report.json
  python3 scripts/render_pdf.py --input ~/.job-radar/tmp/verified_report.json --output ~/Documents/JobRadar/Job_Openings.pdf
  python3 scripts/state_manager.py --record-run
  ```

---

## Repository Structure

```text
job-radar/
├── plugin.json                     # Antigravity plugin manifest
├── hooks.json                      # Antigravity SessionStart missed-run catch-up hook
├── AGENTS.md                       # Universal instructions (Codex, Cursor, Gemini CLI)
├── .claude-plugin/
│   ├── plugin.json                 # Claude Code plugin manifest
│   └── hooks.json                  # Claude Code SessionStart missed-run catch-up hook
├── install.sh                      # 1-command installer for macOS & Linux
├── install.ps1                     # 1-command installer for Windows PowerShell
├── assets/logo.svg                 # Plugin icon
├── skills/
│   ├── job-radar-setup/SKILL.md    # Interactive setup wizard (all agents)
│   └── job-radar-scan/SKILL.md     # Hybrid ATS + live verification + PDF workflow
├── scripts/
│   ├── ui.py                       # Zero-dependency local Web Dashboard (http://127.0.0.1:8765)
│   ├── ats_scanner.py              # Multi-portal scanner (Workday, Phenom, SuccessFactors, SmartRecruiters, Greenhouse, Lever) + precision filter
│   ├── dedup.py                    # SQLite NEW-job tracker
│   ├── render_pdf.py               # Cross-platform Chrome/Edge/Chromium PDF renderer
│   ├── state_manager.py            # Local schedule & missed-run state tracker
│   ├── session_start_hook.py       # Prompt-once missed-run hook (Antigravity + Claude)
│   ├── generate_automation.py      # Generates Antigravity Automation with exact domain & Python permissions
│   └── os_scheduler.py             # macOS launchd / Windows Task Scheduler / Linux systemd generator
└── templates/
    ├── dashboard.html              # Self-contained visual Web UI (no external CDNs)
    ├── report.html                 # Shareable A4 PDF template
    └── industry_presets.json       # Curated sector presets (Biotech, Pharma, Software/AI, Core Eng)
```

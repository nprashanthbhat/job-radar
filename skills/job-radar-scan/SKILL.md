---
name: job-radar-scan
description: Hybrid verified job scanner and shareable PDF generator for Job Radar (works in Antigravity, Claude Code, OpenAI Codex, Cursor, and Gemini CLI). Runs fast Python public ATS API scripts, verifies non-API portals and aggregator leads via browser/web tools, deduplicates against local SQLite history to badge NEW openings, records completion for missed-run tracking, and exports a clean clickable PDF.
---

# Job Radar - Hybrid Scan, Verify & PDF Report Workflow

Execute this workflow whenever the user asks to run a Job Radar scan (including catch-up scans) or when triggered by a scheduled Automation.

### Locating Job Radar Scripts
Resolve `<job_radar_root>` in this order:
1. Two directories above this `SKILL.md` (`../../`) if `scripts/ats_scanner.py` exists there.
2. `~/.gemini/config/plugins/job-radar` (Antigravity).
3. `~/.job-radar/repo` (Claude Code / Codex / Cursor).
4. Current workspace root if `scripts/ats_scanner.py` exists there.

Use `python3` on macOS/Linux and `python` (or `python3`) on Windows.

---

## Step 1: Load User Profile

Read `~/.job-radar/profile.json`.
- If it does not exist, inform the user and guide them through `../job-radar-setup/SKILL.md` first.
- Note: `sector`, `degree`, `experience_level`, `max_age_days`, `locations`, `include_keywords`, `exclude_keywords`, `output_dir`, and any custom sources/targets.

---

## Step 2: Run Fast Public ATS Scanner (Python)

Run `ats_scanner.py` to rapidly query public JSON ATS APIs (Workday, Phenom, SuccessFactors, SmartRecruiters, Greenhouse, Lever) and WordPress/RSS feeds:

```bash
python3 <job_radar_root>/scripts/ats_scanner.py --profile <home>/.job-radar/profile.json --out <home>/.job-radar/tmp/ats_raw.json
```

*(Important for unattended scheduled runs: invoke the exact unquoted command prefix matching `access_grants` - e.g. `python C:/Users/.../scripts/ats_scanner.py ...` on Windows or `python3 /Users/.../scripts/ats_scanner.py ...` on macOS/Linux without extra shell wrappers unless required.)*

- **Graceful fallback if terminal network is blocked:** In unattended/sandboxed runs where `ats_scanner.py` cannot reach external networks, do **not** abort the whole scan! Read `<job_radar_root>/templates/industry_presets.json` for the user's sector and proceed directly to **Step 3** using the `browser` subagent (or web search) on the pre-approved target portal domains.

Inspect `<home>/.job-radar/tmp/ats_raw.json` (when Step 2 succeeds):
- `ats_matches`: already fetched from official ATS APIs (still review eligibility text for exact fit vs. caveats).
- `aggregator_leads`: leads from feeds like BioTecNika - **NEVER include blindly**; verify every promising lead's outbound official company apply URL live!
- `ats_audited_zero`: official ATS portals that cleanly returned 0 matching fresh roles (keep for the Audit section).
- `browser_fallback_targets`: official company portals that require live browser/web verification.

---

## Step 3: Hybrid Live Verification & Discovery

Verify `browser_fallback_targets` and promising `aggregator_leads` using whatever browser or web-inspection capability is available in your active agent runtime:
- **In Antigravity:** delegate live portal verification to the `browser` subagent (`Model: "flash"` by default; batch across 2-3 parallel subagents for speed) and verify all claims against `BROWSER_HOST_FACTS`.
- **In Claude Code / Codex / Cursor / other agents:** use available web fetch, Playwright/browser MCP tools, or `python3 <job_radar_root>/scripts/ats_scanner.py --verify-url "<url>"` to confirm live HTTP 200 status and `JobPosting` JSON-LD `datePosted`.

Strict quality bar for EVERY included opening:
1. Live & open (HTTP 200 / active Apply button; drop 404/closed roles and log them in `audit.screened_out`).
2. Posted or updated within `max_age_days` (if no date is shown, explicitly flag as a caveat or exclude if metadata shows it is stale).
3. Eligibility genuinely matches the user's `degree` and `experience_level` (separate clean `direct_matches` from `caveat_matches`).
4. Never bypass CAPTCHAs, login walls, or access controls.

---

## Step 4: Normalize, Merge & Deduplicate (SQLite)

Write the merged, verified report JSON to `<home>/.job-radar/tmp/verified_report.json`:

```json
{
  "meta": {
    "kicker": "Job Radar | Verified Career Digest",
    "title": "<Profile Title> - Active Job Openings",
    "subtitle": "Curated & directly verified active roles matching your configured criteria.",
    "verified_date": "DD Mon YYYY",
    "freshness_window": "Last N Days (Start - End)",
    "target_profile": "<Degree & Experience Level>",
    "max_age_days": 30
  },
  "highlights": ["Urgent deadline or top pick callout..."],
  "direct_matches": [
    {
      "company": "Company Name",
      "title": "Exact Job Title",
      "req_id": "Optional Req ID",
      "location": "City, Country",
      "posted_date": "24 Nov 2026",
      "deadline": "Optional deadline",
      "urgent": false,
      "eligibility": "Exact degree & experience requirement",
      "bullets": ["Responsibility 1", "Responsibility 2"],
      "apply_url": "https://... or mailto:...",
      "apply_label": "Apply Directly",
      "apply_short_label": "Apply ATS",
      "apply_meta": "domain.com/path or email + subject",
      "reference_url": "Optional verified HR post URL"
    }
  ],
  "caveat_matches": [
    {
      "company": "Company Name",
      "title": "Exact Job Title",
      "req_id": "Optional Req ID",
      "location": "City, Country",
      "posted_date": "20 Nov 2026",
      "deadline": "",
      "urgent": false,
      "caveat": "Clear explanation of degree/experience/date caveat",
      "bullets": ["Responsibility 1"],
      "apply_url": "https://...",
      "apply_label": "Apply Directly",
      "apply_short_label": "Apply ATS",
      "apply_meta": "domain.com/path"
    }
  ],
  "audit": {
    "zero_match_portals": ["Company A", "Company B"],
    "screened_out": ["Company X Role - official link returned 404 (closed)"],
    "tips": ["Actionable sector tip"]
  }
}
```

Run `dedup.py` to badge brand-new roles (`"is_new": true`) against `~/.job-radar/seen_jobs.db`:

```bash
python3 "<job_radar_root>/scripts/dedup.py" \
  --input "<home>/.job-radar/tmp/verified_report.json" \
  --db "<home>/.job-radar/seen_jobs.db"
```

---

## Step 5: Render Shareable PDF & Record Completed Run

1. Render the dated PDF into the user's configured `output_dir`:
   ```bash
   python3 "<job_radar_root>/scripts/render_pdf.py" \
     --input "<home>/.job-radar/tmp/verified_report.json" \
     --output "<output_dir>/Job_Openings_<YYYY-MM-DD>.pdf"
   ```
2. **Record the completed run** in `~/.job-radar/state.json` (advances `next_due_at` so the missed-run catch-up hook resets cleanly):
   ```bash
   python3 "<job_radar_root>/scripts/state_manager.py" --record-run
   ```
3. Respond concisely with:
   - Clickable path to the saved PDF (or fallback HTML if no Chrome/Edge/Chromium is installed)
   - Counts of **Total Verified Open Roles** (`Direct` + `Conditional`) and **NEW Since Last Run**
   - Any **Urgent Deadlines** (closing within 3 days)
   - A clean markdown summary table that **MUST include a clickable Apply Link column** for every single opening:
     ```markdown
     | # | Company | Role | Location | Posted | Apply |
     |---|---|---|---|---|---|
     | 1 | Company Name | Job Title | City | 01 Dec 2026 | [Apply](https://...) |
     ```
     *(For email-based HR openings, include the clickable `mailto:` link + visible email address and any required subject line.)*

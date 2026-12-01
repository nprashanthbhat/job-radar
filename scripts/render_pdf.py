#!/usr/bin/env python3
"""
Job Radar — Cross-Platform Shareable PDF Generator (Python 3 stdlib only).

Populates templates/report.html from a verified jobs JSON payload and renders a
polished A4 PDF with clickable apply links via headless Chrome / Edge / Chromium
on macOS, Windows, and Linux. Falls back cleanly to saving the ready-to-print
HTML file if no compatible headless browser is installed.

Usage:
  python3 render_pdf.py --input /tmp/verified_jobs.json --output ~/Documents/JobRadar/Job_Openings_2026-11-30.pdf
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def find_headless_browser() -> Optional[str]:
    system = platform.system().lower()
    candidates: List[str] = []

    env_override = os.environ.get("JOB_RADAR_CHROME_BIN")
    if env_override:
        candidates.append(env_override)

    if system == "darwin":
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ])
    elif system == "windows":
        prog = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        prog86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        localapp = os.environ.get("LOCALAPPDATA", "")
        candidates.extend([
            os.path.join(prog, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(prog86, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(localapp, "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(prog86, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(prog, "Microsoft", "Edge", "Application", "msedge.exe"),
            os.path.join(prog, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
        ])

    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            candidates.append(found)

    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def build_summary_row(idx: int, job: Dict[str, Any], is_caveat: bool) -> str:
    new_tag = '<span class="tier-tag tag-new">New</span>' if job.get("is_new") else ""
    tier_tag = (
        '<span class="tier-tag tier-2">Caveat</span>'
        if is_caveat
        else '<span class="tier-tag tier-1">Strong Match</span>'
    )
    req_sub = (
        f'<br><span style="color:#64748B;font-size:7.3pt;">Req {esc(job["req_id"])}</span>'
        if job.get("req_id")
        else ""
    )
    posted_line = esc(job.get("posted_date", "Recent"))
    deadline_line = ""
    if job.get("deadline"):
        cls = ' class="urgent-text"' if job.get("urgent") else ' style="color:#64748B;font-size:7.3pt;"'
        deadline_line = f"<br><span{cls}>{esc(job['deadline'])}</span>"

    apply_url = job.get("apply_url") or "#"
    apply_short = job.get("apply_short_label") or ("Email HR" if str(apply_url).startswith("mailto:") else "Apply ATS")

    return (
        "<tr>"
        f"<td><strong>{idx}</strong></td>"
        f"<td><strong>{esc(job.get('company'))}</strong><br>{new_tag}{tier_tag}</td>"
        f"<td>{esc(job.get('title'))}{req_sub}</td>"
        f"<td>{esc(job.get('location'))}</td>"
        f"<td>{posted_line}{deadline_line}</td>"
        f'<td><a class="apply-mini" href="{esc(apply_url)}">{esc(apply_short)} &rarr;</a></td>'
        "</tr>"
    )


def build_job_card(idx: int, job: Dict[str, Any], is_caveat: bool) -> str:
    card_cls = "job-card caveat-card" if is_caveat else "job-card"
    new_badge = ' <span class="tier-tag tag-new" style="vertical-align:middle;">NEW</span>' if job.get("is_new") else ""
    req_badge = f' <span class="req-id">Req {esc(job["req_id"])}</span>' if job.get("req_id") else ""

    date_pill_cls = "pill pill-urgent" if job.get("urgent") else "pill pill-date"
    date_text = job.get("deadline") if job.get("urgent") and job.get("deadline") else (
        f"Posted {job.get('posted_date', 'Recent')}"
        + (f" ({job['deadline']})" if job.get("deadline") else "")
    )

    elig_html = ""
    if job.get("eligibility"):
        elig_html = f'<div class="elig-box"><strong>Eligibility:</strong> {esc(job["eligibility"])}</div>'

    caveat_html = ""
    if job.get("caveat"):
        caveat_html = f'<div class="caveat-strip"><strong>Caveat:</strong> {esc(job["caveat"])}</div>'

    bullets = job.get("bullets") or []
    bullets_html = ""
    if bullets:
        li_items = "".join(f"<li>{esc(b)}</li>" for b in bullets)
        bullets_html = f'<ul class="scope-list">{li_items}</ul>'

    apply_url = job.get("apply_url") or "#"
    apply_btn_label = job.get("apply_label") or ("Email CV to HR" if str(apply_url).startswith("mailto:") else "Apply Directly")
    apply_meta = job.get("apply_meta") or str(apply_url).replace("https://", "").replace("http://", "")

    ref_link = ""
    if job.get("reference_url"):
        ref_link = f' &bull; <a href="{esc(job["reference_url"])}">Reference Post</a>'

    return f"""
    <div class="{card_cls}">
      <div class="card-top">
        <div class="card-title-block">
          <div class="company-line">{idx}. {esc(job.get("company"))}{new_badge}</div>
          <h3 class="role-title">{esc(job.get("title"))}{req_badge}</h3>
        </div>
        <div class="card-badges">
          <span class="pill pill-loc">{esc(job.get("location"))}</span>
          <span class="{date_pill_cls}">{esc(date_text)}</span>
        </div>
      </div>
      {elig_html}
      {caveat_html}
      {bullets_html}
      <div class="apply-bar">
        <a class="apply-btn" href="{esc(apply_url)}">{esc(apply_btn_label)} &rarr;</a>
        <div class="apply-meta">{esc(apply_meta)}{ref_link}</div>
      </div>
    </div>
    """


def render_html(payload: Dict[str, Any], template_text: str) -> str:
    meta = payload.get("meta") or {}
    verified_date = meta.get("verified_date") or dt.date.today().strftime("%d %b %Y")
    title = meta.get("title") or "Verified Job Openings Digest"
    subtitle = meta.get("subtitle") or "Curated & directly verified active roles matching your configured Job Radar criteria."
    kicker = meta.get("kicker") or "Job Radar • Verified Career Digest"
    freshness = meta.get("freshness_window") or f"Last {meta.get('max_age_days', 30)} Days"
    target_profile = meta.get("target_profile") or "Configured Profile"

    direct = payload.get("direct_matches") or []
    caveat = payload.get("caveat_matches") or []
    all_jobs = [(j, False) for j in direct] + [(j, True) for j in caveat]

    new_total = sum(1 for j, _ in all_jobs if j.get("is_new"))
    new_pill = f'<div class="meta-pill"><strong>New This Run:</strong> {new_total}</div>' if new_total > 0 else ""

    meta_pills = "".join([
        f'<div class="meta-pill"><strong>Verified On:</strong> {esc(verified_date)}</div>',
        f'<div class="meta-pill"><strong>Freshness Window:</strong> {esc(freshness)}</div>',
        f'<div class="meta-pill"><strong>Target Profile:</strong> {esc(target_profile)}</div>',
        f'<div class="meta-pill"><strong>Verified Roles:</strong> {len(all_jobs)} Active ({len(direct)} Direct + {len(caveat)} Conditional)</div>',
        new_pill,
    ])

    highlights = payload.get("highlights") or []
    if not highlights:
        for j, _ in all_jobs:
            if j.get("urgent"):
                highlights.append(f"{j.get('company')} — {j.get('title')} ({j.get('deadline', 'Closing soon')})")

    urgent_html = ""
    if highlights:
        li_html = "".join(f"<li>{esc(h)}</li>" for h in highlights)
        urgent_html = f"""
        <div class="alert-box">
          <div class="alert-title">Apply First — Priority Picks &amp; Upcoming Deadlines</div>
          <ul class="alert-list">{li_html}</ul>
        </div>
        """

    if all_jobs:
        summary_rows = "\n".join(build_summary_row(i + 1, j, is_cav) for i, (j, is_cav) in enumerate(all_jobs))
    else:
        summary_rows = '<tr><td colspan="6" style="text-align:center;padding:14px;color:#64748B;">No active verified openings matched your criteria in this freshness window.</td></tr>'

    direct_html = ""
    if direct:
        cards = "\n".join(build_job_card(i + 1, j, False) for i, j in enumerate(direct))
        direct_html = f"""
        <div class="section-header page-break">
          <h2>Section 1: Top Verified Matches</h2>
          <span class="section-badge">{len(direct)} Open Role{"s" if len(direct) != 1 else ""}</span>
        </div>
        <p class="section-intro">Directly verified open on official company career portals or HR announcements within your configured freshness window.</p>
        {cards}
        """

    caveat_html = ""
    if caveat:
        start_idx = len(direct) + 1
        cards = "\n".join(build_job_card(start_idx + i, j, True) for i, j in enumerate(caveat))
        caveat_html = f"""
        <div class="section-header">
          <h2>Section 2: Additional Verified Openings (Review Caveats Before Applying)</h2>
          <span class="section-badge amber">{len(caveat)} Open Role{"s" if len(caveat) != 1 else ""}</span>
        </div>
        <p class="section-intro">Verified active and recent on legitimate portals, with specific eligibility, date, or career-level notes to review.</p>
        {cards}
        """

    audit = payload.get("audit") or {}
    zero_portals = audit.get("zero_match_portals") or []
    screened_out = audit.get("screened_out") or []
    tips = audit.get("tips") or []

    audit_parts = []
    if zero_portals or screened_out:
        zp_html = f"<p><strong>Checked With 0 Matching Fresh Roles:</strong> {esc(', '.join(zero_portals))}</p>" if zero_portals else ""
        so_html = ""
        if screened_out:
            so_items = "".join(f"<li>{esc(s)}</li>" for s in screened_out)
            so_html = f"<p><strong>Screened Out (Expired / Closed / Out of Scope):</strong></p><ul>{so_items}</ul>"
        audit_parts.append(f'<div class="info-panel"><h3>Portals Audited</h3>{zp_html}{so_html}</div>')

    if tips:
        tip_items = "".join(f"<li>{esc(t)}</li>" for t in tips)
        audit_parts.append(f'<div class="info-panel"><h3>Candidate Application Tips</h3><ul>{tip_items}</ul></div>')

    audit_html = ""
    if audit_parts:
        audit_html = f"""
        <div class="section-header">
          <h2>Section 3: Verification Audit &amp; Next Steps</h2>
          <span class="section-badge">Audit Summary</span>
        </div>
        {"".join(audit_parts)}
        """

    replacements = {
        "{{DOC_TITLE}}": esc(title),
        "{{FOOTER_LEFT}}": esc(f"{title} | Verified {verified_date}"),
        "{{HERO_KICKER}}": esc(kicker),
        "{{HERO_TITLE}}": esc(title),
        "{{HERO_SUBTITLE}}": esc(subtitle),
        "{{META_PILLS}}": meta_pills,
        "{{URGENT_SECTION}}": urgent_html,
        "{{SUMMARY_BADGE}}": esc(f"Verified Live on {verified_date}"),
        "{{SUMMARY_ROWS}}": summary_rows,
        "{{DIRECT_SECTION}}": direct_html,
        "{{CAVEAT_SECTION}}": caveat_html,
        "{{AUDIT_SECTION}}": audit_html,
        "{{VERIFIED_DATE}}": esc(verified_date),
    }

    out = template_text
    for k, v in replacements.items():
        out = out.replace(k, v)
    return out


def convert_html_to_pdf(html_path: Path, pdf_path: Path, browser_bin: str) -> Tuple[bool, str]:
    file_uri = html_path.resolve().as_uri()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)

    last_err = ""
    for headless_flag in ("--headless=new", "--headless"):
        profile_dir = tempfile.mkdtemp(prefix="jobradar_chrome_")
        cmd = [
            browser_bin,
            headless_flag,
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-background-networking",
            f"--user-data-dir={profile_dir}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={str(pdf_path.resolve())}",
            file_uri,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
            if proc.returncode == 0 and pdf_path.exists() and pdf_path.stat().st_size > 1024:
                return True, f"Rendered with {browser_bin} ({headless_flag})"
            last_err = (proc.stderr or proc.stdout or f"exit {proc.returncode}")[:240]
        except Exception as e:
            last_err = str(e)
        finally:
            shutil.rmtree(profile_dir, ignore_errors=True)
    return False, f"Headless print failed with {browser_bin}: {last_err}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Render verified Job Radar JSON to a shareable PDF")
    parser.add_argument("--input", required=True, help="Path to verified jobs JSON")
    parser.add_argument("--output", required=True, help="Target PDF path (e.g. ~/Documents/JobRadar/Jobs.pdf)")
    parser.add_argument(
        "--template",
        default=str(Path(__file__).resolve().parent.parent / "templates" / "report.html"),
    )
    parser.add_argument("--keep-html", action="store_true", help="Keep intermediate HTML alongside PDF")
    args = parser.parse_args()

    in_path = Path(args.input).expanduser()
    pdf_path = Path(args.output).expanduser()
    tpl_path = Path(args.template).expanduser()

    if not in_path.exists():
        print(f"ERROR: Input JSON not found: {in_path}", file=sys.stderr)
        return 2
    if not tpl_path.exists():
        print(f"ERROR: Template not found: {tpl_path}", file=sys.stderr)
        return 2

    payload = json.loads(in_path.read_text(encoding="utf-8"))
    template_text = tpl_path.read_text(encoding="utf-8")
    rendered = render_html(payload, template_text)

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    html_path = pdf_path.with_suffix(".html")
    html_path.write_text(rendered, encoding="utf-8")

    browser = find_headless_browser()
    if not browser:
        result = {
            "status": "html_only",
            "html_path": str(html_path.resolve()),
            "pdf_path": None,
            "message": "No Chrome/Edge/Chromium binary detected. Saved ready-to-print HTML; open in any browser and Print -> Save as PDF.",
        }
        print(json.dumps(result, indent=2))
        return 0

    ok, detail = convert_html_to_pdf(html_path, pdf_path, browser)
    if ok:
        if not args.keep_html:
            try:
                html_path.unlink()
            except OSError:
                pass
        result = {
            "status": "pdf_created",
            "pdf_path": str(pdf_path.resolve()),
            "html_path": str(html_path.resolve()) if args.keep_html else None,
            "browser_used": browser,
            "size_bytes": pdf_path.stat().st_size,
            "detail": detail,
        }
        print(json.dumps(result, indent=2))
        return 0

    result = {
        "status": "html_fallback",
        "html_path": str(html_path.resolve()),
        "pdf_path": None,
        "detail": detail,
    }
    print(json.dumps(result, indent=2))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

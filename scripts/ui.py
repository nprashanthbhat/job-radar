#!/usr/bin/env python3
"""
Job Radar - Local Zero-Dependency Web Dashboard & Setup UI (Python 3 stdlib only).

Launches a localhost-only web interface (http://127.0.0.1:8765) so any user can
visually configure their Job Radar profile, run fast public ATS scans, export
shareable PDFs, check missed-run status, and view past reports without editing JSON.

Usage:
  python3 scripts/ui.py
  python3 scripts/ui.py --port 8765 --no-browser
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import mimetypes
import os
import platform
import socket
import sqlite3
import subprocess
import sys
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import dedup  # noqa: E402
import os_scheduler  # noqa: E402
import render_pdf  # noqa: E402
import state_manager  # noqa: E402

HOME_DATA_DIR = Path.home() / ".job-radar"
PROFILE_PATH = HOME_DATA_DIR / "profile.json"
STATE_PATH = HOME_DATA_DIR / "state.json"
SEEN_DB_PATH = HOME_DATA_DIR / "seen_jobs.db"
ATS_CACHE_PATH = HOME_DATA_DIR / "tmp" / "ats_raw.json"
PROGRESS_PATH = HOME_DATA_DIR / "tmp" / "scan_progress.json"
DASHBOARD_HTML_PATH = REPO_DIR / "templates" / "dashboard.html"
PRESETS_PATH = REPO_DIR / "templates" / "industry_presets.json"


def detect_iana_timezone() -> str:
    env_tz = os.environ.get("TZ")
    if env_tz and "/" in env_tz:
        return env_tz
    try:
        localtime = Path("/etc/localtime")
        if localtime.is_symlink():
            target = str(localtime.resolve())
            if "zoneinfo/" in target:
                return target.split("zoneinfo/", 1)[1]
    except Exception:
        pass
    try:
        tz_file = Path("/etc/timezone")
        if tz_file.exists():
            txt = tz_file.read_text(encoding="utf-8").strip()
            if txt:
                return txt
    except Exception:
        pass
    return "Asia/Kolkata"


def default_profile() -> Dict[str, Any]:
    return {
        "profile_name": "Biotech Engineer Fresher - India",
        "sector": "biotech_life_sciences",
        "degree": "B.Tech / B.E. Biotechnology",
        "experience_level": "fresher",
        "max_age_days": 30,
        "locations": ["India"],
        "include_keywords": [
            "biotechnology",
            "bioprocess",
            "bioinformatics",
            "molecular biology",
            "microbiology",
        ],
        "exclude_keywords": ["medical coding", "sales"],
        "output_dir": str(Path.home() / "Documents" / "JobRadar"),
        "custom_ats_sources": [],
        "custom_browser_targets": [],
    }


def load_profile() -> tuple[Dict[str, Any], bool]:
    if PROFILE_PATH.exists():
        try:
            data = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
            merged = default_profile()
            merged.update(data)
            return merged, True
        except Exception:
            pass
    return default_profile(), False


def count_seen_jobs() -> int:
    if not SEEN_DB_PATH.exists():
        return 0
    try:
        conn = sqlite3.connect(str(SEEN_DB_PATH))
        try:
            row = conn.execute("SELECT COUNT(*) FROM seen_jobs").fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()
    except Exception:
        return 0


def human_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def list_reports(output_dir: str) -> List[Dict[str, Any]]:
    folder = Path(output_dir).expanduser()
    if not folder.exists() or not folder.is_dir():
        return []
    items: List[Dict[str, Any]] = []
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() in (".pdf", ".html"):
            st = p.stat()
            items.append({
                "name": p.name,
                "size_bytes": st.st_size,
                "size_human": human_size(st.st_size),
                "mtime": st.st_mtime,
                "modified": dt.datetime.fromtimestamp(st.st_mtime).strftime("%d %b %Y, %I:%M %p"),
            })
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items[:50]


def pick_free_port(preferred: int) -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 20)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return 0


class JobRadarHandler(BaseHTTPRequestHandler):
    server_version = "JobRadarUI/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep terminal clean unless debugging
        if os.environ.get("JOB_RADAR_UI_VERBOSE"):
            super().log_message(format, *args)

    def _is_local_host(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        return host in ("127.0.0.1", "localhost", "")

    def _is_safe_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        parsed = urllib.parse.urlparse(origin)
        return (parsed.hostname or "").lower() in ("127.0.0.1", "localhost")

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > 5 * 1024 * 1024:
            raise ValueError("Request payload too large")
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

    def do_GET(self) -> None:
        if not self._is_local_host():
            self._send_json({"error": "Forbidden host"}, HTTPStatus.FORBIDDEN)
            return

        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            if not DASHBOARD_HTML_PATH.exists():
                self._send_json({"error": "dashboard.html not found"}, HTTPStatus.NOT_FOUND)
                return
            html_bytes = DASHBOARD_HTML_PATH.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html_bytes)
            return

        if path == "/api/bootstrap":
            profile, exists = load_profile()
            presets = json.loads(PRESETS_PATH.read_text(encoding="utf-8")) if PRESETS_PATH.exists() else {"sectors": {}}
            state = state_manager.load_state(STATE_PATH)
            if state:
                state["next_due_human"] = state_manager.format_local_human(state.get("next_due_at"))
                state["last_run_human"] = state_manager.format_local_human(state.get("last_run_at"))
            due_status = state_manager.check_due(STATE_PATH, mark_prompted=False)
            last_scan = None
            if ATS_CACHE_PATH.exists():
                try:
                    last_scan = json.loads(ATS_CACHE_PATH.read_text(encoding="utf-8"))
                except Exception:
                    last_scan = None

            self._send_json({
                "profile": profile,
                "profile_exists": exists,
                "presets": presets,
                "state": state,
                "due_status": due_status,
                "seen_count": count_seen_jobs(),
                "reports": list_reports(profile.get("output_dir", "")),
                "last_ats_scan": last_scan,
                "system": {
                    "os": platform.system().lower(),
                    "timezone": detect_iana_timezone(),
                    "default_output_dir": str(Path.home() / "Documents" / "JobRadar"),
                    "browser_found": render_pdf.find_headless_browser() is not None,
                    "repo_dir": str(REPO_DIR),
                },
            })
            return

        if path == "/api/scan-progress":
            if PROGRESS_PATH.exists():
                try:
                    self._send_json(json.loads(PROGRESS_PATH.read_text(encoding="utf-8")))
                    return
                except Exception:
                    pass
            self._send_json({"running": False, "completed": 0, "total": 0, "percent": 0, "current_company": ""})
            return

        if path == "/api/reports/open":
            qs = urllib.parse.parse_qs(parsed.query)
            fname = (qs.get("name") or [""])[0]
            if not fname or "/" in fname or "\\" in fname or ".." in fname:
                self._send_json({"error": "Invalid filename"}, HTTPStatus.BAD_REQUEST)
                return
            profile, _ = load_profile()
            out_dir = Path(profile.get("output_dir", str(Path.home() / "Documents" / "JobRadar"))).expanduser().resolve()
            target = (out_dir / fname).resolve()
            try:
                target.relative_to(out_dir)
            except ValueError:
                self._send_json({"error": "Access denied"}, HTTPStatus.FORBIDDEN)
                return
            if not target.exists() or not target.is_file() or target.suffix.lower() not in (".pdf", ".html"):
                self._send_json({"error": "Report not found"}, HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Disposition", f'inline; filename="{target.name}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if not self._is_local_host() or not self._is_safe_origin():
            self._send_json({"error": "Forbidden origin"}, HTTPStatus.FORBIDDEN)
            return

        path = urllib.parse.urlparse(self.path).path
        try:
            body = self._read_json_body()
        except Exception as e:
            self._send_json({"error": f"Invalid JSON: {e}"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/profile":
            profile_in = body.get("profile") or {}
            schedule_in = body.get("schedule") or {}

            merged = default_profile()
            merged.update({
                "profile_name": str(profile_in.get("profile_name") or merged["profile_name"]).strip(),
                "sector": str(profile_in.get("sector") or merged["sector"]).strip(),
                "degree": str(profile_in.get("degree") or "").strip(),
                "experience_level": str(profile_in.get("experience_level") or "fresher").strip(),
                "max_age_days": max(1, min(90, int(profile_in.get("max_age_days") or 30))),
                "locations": [str(x).strip() for x in (profile_in.get("locations") or []) if str(x).strip()],
                "include_keywords": [str(x).strip() for x in (profile_in.get("include_keywords") or []) if str(x).strip()],
                "exclude_keywords": [str(x).strip() for x in (profile_in.get("exclude_keywords") or []) if str(x).strip()],
                "output_dir": str(Path(str(profile_in.get("output_dir") or merged["output_dir"])).expanduser()),
                "custom_ats_sources": profile_in.get("custom_ats_sources") or [],
                "custom_browser_targets": profile_in.get("custom_browser_targets") or [],
            })

            HOME_DATA_DIR.mkdir(parents=True, exist_ok=True)
            PROFILE_PATH.write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")

            cad = str(schedule_in.get("cadence") or "weekly").lower()
            if cad == "disabled":
                st = state_manager.set_schedule(
                    STATE_PATH,
                    cadence="weekly",
                    days=schedule_in.get("days") or ["MON"],
                    time_str=str(schedule_in.get("time") or "09:00"),
                    tz_name="local",
                    enabled=False,
                )
            else:
                st = state_manager.set_schedule(
                    STATE_PATH,
                    cadence=cad if cad in ("hourly", "daily", "weekly", "biweekly") else "weekly",
                    days=schedule_in.get("days") or ["MON"],
                    time_str=str(schedule_in.get("time") or "09:00"),
                    tz_name="local",
                    enabled=True,
                )
            self._send_json({"ok": True, "profile": merged, "state": st})
            return

        if path == "/api/scan":
            if not PROFILE_PATH.exists():
                self._send_json({"error": "Save your profile first before scanning."}, HTTPStatus.BAD_REQUEST)
                return
            ATS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            PROGRESS_PATH.write_text(
                json.dumps({
                    "running": True,
                    "completed": 0,
                    "total": 0,
                    "percent": 2,
                    "current_company": "Starting search...",
                    "matches_so_far": 0,
                    "leads_so_far": 0,
                    "elapsed_seconds": 0,
                    "eta_seconds": 35,
                }),
                encoding="utf-8",
            )
            cmd = [
                sys.executable,
                str(SCRIPT_DIR / "ats_scanner.py"),
                "--profile",
                str(PROFILE_PATH),
                "--presets",
                str(PRESETS_PATH),
                "--progress-file",
                str(PROGRESS_PATH),
                "--out",
                str(ATS_CACHE_PATH),
            ]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
                if proc.returncode != 0 or not ATS_CACHE_PATH.exists():
                    PROGRESS_PATH.write_text(json.dumps({"running": False, "percent": 0, "current_company": "Error"}), encoding="utf-8")
                    self._send_json(
                        {"error": (proc.stderr or proc.stdout or "ATS scan failed")[:400]},
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                    )
                    return
                scan_data = json.loads(ATS_CACHE_PATH.read_text(encoding="utf-8"))
                self._send_json(scan_data)
            except subprocess.TimeoutExpired:
                PROGRESS_PATH.write_text(json.dumps({"running": False, "percent": 0, "current_company": "Timed out"}), encoding="utf-8")
                self._send_json({"error": "Scan timed out after 180 seconds."}, HTTPStatus.GATEWAY_TIMEOUT)
            return

        if path == "/api/export-pdf":
            profile, _ = load_profile()
            matches = body.get("matches") or []
            zero_portals = body.get("zero_match_portals") or []
            screened_out = body.get("screened_out") or []
            today = dt.date.today()
            max_days = int(profile.get("max_age_days") or 30)
            start_day = today - dt.timedelta(days=max_days)

            direct_items = []
            caveat_items = []
            for m in matches:
                desc = str(m.get("description_preview") or "").strip()
                bullets = [desc[:260] + ("..." if len(desc) > 260 else "")] if desc else ["Verified open on official company website."]
                apply_url = str(m.get("apply_url") or "#")
                is_email = apply_url.startswith("mailto:")
                entry = {
                    "company": m.get("company", "Unknown"),
                    "title": m.get("title", "Open Role"),
                    "req_id": m.get("req_id", ""),
                    "location": m.get("location", "Not specified"),
                    "posted_date": m.get("posted_date", "Recent"),
                    "deadline": m.get("deadline", ""),
                    "urgent": bool(m.get("urgent", False)),
                    "eligibility": m.get("eligibility") or m.get("match_reason") or f"Matched profile ({profile.get('degree') or profile.get('experience_level', 'configured')}).",
                    "caveat": m.get("caveat") or "",
                    "bullets": bullets,
                    "apply_url": apply_url,
                    "apply_label": "Email HR" if is_email else "Apply Directly",
                    "apply_short_label": "Email HR" if is_email else "Apply",
                    "apply_meta": apply_url.replace("mailto:", "").replace("https://", "").replace("http://", ""),
                    "reference_url": m.get("reference_url") or "",
                }
                if m.get("tier") == "caveat" or entry["caveat"]:
                    caveat_items.append(entry)
                else:
                    direct_items.append(entry)

            report_payload = {
                "meta": {
                    "kicker": "Job Radar | Verified Career Digest",
                    "title": f"{profile.get('profile_name', 'Job Radar')} - Active Openings",
                    "subtitle": "Directly verified active openings matching your Job Radar preferences.",
                    "verified_date": today.strftime("%d %b %Y"),
                    "freshness_window": f"{start_day.strftime('%d %b')} - {today.strftime('%d %b %Y')} (<= {max_days} Days)",
                    "target_profile": f"{profile.get('degree') or 'Configured'} ({profile.get('experience_level', 'fresher')})",
                    "max_age_days": max_days,
                },
                "highlights": [],
                "direct_matches": direct_items,
                "caveat_matches": caveat_items,
                "audit": {
                    "zero_match_portals": zero_portals,
                    "screened_out": screened_out[:12],
                    "tips": [
                        "Always review the official job link before applying, and tailor your resume to highlight relevant project or internship skills."
                    ],
                },
            }

            tmp_json = HOME_DATA_DIR / "tmp" / "ui_report.json"
            tmp_json.parent.mkdir(parents=True, exist_ok=True)
            tmp_json.write_text(json.dumps(report_payload, indent=2, ensure_ascii=False), encoding="utf-8")

            # Run SQLite deduplication on both direct and caveat matches
            conn = sqlite3.connect(str(SEEN_DB_PATH))
            try:
                dedup.init_db(conn)
                s1 = dedup.process_jobs(report_payload["direct_matches"], conn, today.isoformat(), dry_run=False)
                s2 = dedup.process_jobs(report_payload["caveat_matches"], conn, today.isoformat(), dry_run=False)
                stats = {"new": s1["new"] + s2["new"], "returning": s1["returning"] + s2["returning"]}
            finally:
                conn.close()
            report_payload["dedup_summary"] = {"new_count": stats["new"], "returning_count": stats["returning"]}
            tmp_json.write_text(json.dumps(report_payload, indent=2, ensure_ascii=False), encoding="utf-8")

            out_dir = Path(profile.get("output_dir") or str(Path.home() / "Documents" / "JobRadar")).expanduser()
            out_dir.mkdir(parents=True, exist_ok=True)
            pdf_out = out_dir / f"Job_Openings_{today.isoformat()}.pdf"

            tpl_text = (REPO_DIR / "templates" / "report.html").read_text(encoding="utf-8")
            rendered_html = render_pdf.render_html(report_payload, tpl_text)
            html_out = pdf_out.with_suffix(".html")
            html_out.write_text(rendered_html, encoding="utf-8")

            browser = render_pdf.find_headless_browser()
            status_str = "html_only"
            saved_path = html_out
            if browser:
                ok, _detail = render_pdf.convert_html_to_pdf(html_out, pdf_out, browser)
                if ok:
                    status_str = "pdf_created"
                    saved_path = pdf_out
                    try:
                        html_out.unlink()
                    except OSError:
                        pass

            state_manager.record_run(STATE_PATH)
            self._send_json({
                "ok": True,
                "status": status_str,
                "saved_path": str(saved_path.resolve()),
                "filename": saved_path.name,
                "dedup": report_payload["dedup_summary"],
            })
            return

        if path == "/api/os-schedule":
            cad = str(body.get("cadence") or "weekly").lower()
            days = body.get("days") or ["MON"]
            time_str = str(body.get("time") or "09:00")
            agent = str(body.get("agent") or "standalone")
            parts = time_str.split(":")
            hh, mm = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
            sys_name = platform.system().lower()
            if sys_name == "darwin":
                snippet = os_scheduler.generate_macos_plist(REPO_DIR, cad, days, hh, mm, agent)
            elif sys_name == "windows":
                snippet = os_scheduler.generate_windows_ps1(REPO_DIR, cad, days, time_str, agent)
            else:
                snippet = os_scheduler.generate_linux_systemd(REPO_DIR, cad, days, hh, mm, agent)
            self._send_json({"ok": True, "snippet": snippet})
            return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch Job Radar local Web Dashboard")
    parser.add_argument("--port", type=int, default=8765, help="Preferred localhost port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser window")
    args = parser.parse_args()

    port = pick_free_port(args.port)
    server = ThreadingHTTPServer(("127.0.0.1", port), JobRadarHandler)
    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"

    print(f"Job Radar Dashboard running at {url}")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Job Radar Dashboard.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""
Job Radar - Local SQLite Deduplication Tracker (Python 3 stdlib only).

Tracks previously seen job openings in ~/.job-radar/seen_jobs.db so scheduled
runs can badge brand-new roles ("NEW") versus returning openings.

Usage:
  python3 dedup.py --input /tmp/verified_jobs.json --output /tmp/verified_jobs_dedup.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List


def make_job_key(job: Dict[str, Any]) -> str:
    company = str(job.get("company", "")).strip().lower()
    req_id = str(job.get("req_id", "")).strip().lower()
    apply_url = str(job.get("apply_url", "")).strip().lower()
    title = str(job.get("title", "")).strip().lower()
    location = str(job.get("location", "")).strip().lower()

    if req_id and company:
        raw = f"{company}::req::{req_id}"
    elif apply_url:
        raw = f"url::{apply_url}"
    else:
        raw = f"{company}::{title}::{location}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_jobs (
            job_key TEXT PRIMARY KEY,
            company TEXT NOT NULL,
            title TEXT NOT NULL,
            apply_url TEXT,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL
        )
        """
    )
    conn.commit()


def process_jobs(
    jobs: List[Dict[str, Any]],
    conn: sqlite3.Connection,
    today_iso: str,
    dry_run: bool,
) -> Dict[str, int]:
    cur = conn.cursor()
    new_count = 0
    returning_count = 0

    for job in jobs:
        key = make_job_key(job)
        row = cur.execute(
            "SELECT first_seen FROM seen_jobs WHERE job_key = ?", (key,)
        ).fetchone()
        if row is None:
            job["is_new"] = True
            job["first_seen"] = today_iso
            new_count += 1
            if not dry_run:
                cur.execute(
                    """
                    INSERT INTO seen_jobs (job_key, company, title, apply_url, first_seen, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        key,
                        str(job.get("company", "")),
                        str(job.get("title", "")),
                        str(job.get("apply_url", "")),
                        today_iso,
                        today_iso,
                    ),
                )
        else:
            job["is_new"] = False
            job["first_seen"] = row[0]
            returning_count += 1
            if not dry_run:
                cur.execute(
                    "UPDATE seen_jobs SET last_seen = ? WHERE job_key = ?",
                    (today_iso, key),
                )

    if not dry_run:
        conn.commit()
    return {"new": new_count, "returning": returning_count}


def main() -> int:
    parser = argparse.ArgumentParser(description="Deduplicate verified jobs via SQLite")
    parser.add_argument("--input", required=True, help="Path to verified jobs JSON")
    parser.add_argument("--output", help="Path to write annotated JSON (defaults to overwriting --input)")
    parser.add_argument("--db", default=str(Path.home() / ".job-radar" / "seen_jobs.db"))
    parser.add_argument("--dry-run", action="store_true", help="Check new vs returning without updating DB")
    args = parser.parse_args()

    in_path = Path(args.input).expanduser()
    if not in_path.exists():
        print(f"ERROR: Input JSON not found: {in_path}", file=sys.stderr)
        return 2

    data: Dict[str, Any] = json.loads(in_path.read_text(encoding="utf-8"))
    db_path = Path(args.db).expanduser()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    today_iso = dt.date.today().isoformat()
    conn = sqlite3.connect(str(db_path))
    try:
        init_db(conn)
        totals = {"new": 0, "returning": 0}
        for key in ("direct_matches", "caveat_matches", "jobs"):
            if isinstance(data.get(key), list):
                stats = process_jobs(data[key], conn, today_iso, args.dry_run)
                totals["new"] += stats["new"]
                totals["returning"] += stats["returning"]
    finally:
        conn.close()

    data["dedup_summary"] = {
        "new_count": totals["new"],
        "returning_count": totals["returning"],
        "db_path": str(db_path),
    }

    out_path = Path(args.output).expanduser() if args.output else in_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Dedup complete: {totals['new']} NEW, {totals['returning']} returning saved to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

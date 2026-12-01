#!/usr/bin/env python3
"""
Job Radar — Public ATS & JSON-LD Scanner (Zero external dependencies, Python 3 stdlib only).

Supports:
  - Workday CXS public JSON API
  - SmartRecruiters public postings API
  - Greenhouse public boards API
  - Lever public postings API
  - WordPress REST API (e.g., BioTecNika aggregator feed)
  - Direct URL verification & schema.org JobPosting JSON-LD extraction (--verify-url)

Usage:
  python3 ats_scanner.py --profile ~/.job-radar/profile.json --out /tmp/ats_results.json
  python3 ats_scanner.py --verify-url "https://jobs.danaher.com/..."
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)

CITY_ALIASES: Dict[str, List[str]] = {
    "bengaluru": ["bengaluru", "bangalore", "blr"],
    "bangalore": ["bengaluru", "bangalore", "blr"],
    "mumbai": ["mumbai", "navi mumbai", "thane", "maharashtra"],
    "navi mumbai": ["navi mumbai", "mumbai"],
    "delhi ncr": ["delhi", "new delhi", "gurugram", "gurgaon", "noida", "faridabad", "ncr"],
    "hyderabad": ["hyderabad", "secunderabad", "telangana", "jadcherla"],
    "chennai": ["chennai", "tamil nadu"],
    "pune": ["pune", "maharashtra"],
    "india": ["india", "bengaluru", "bangalore", "hyderabad", "mumbai", "pune", "chennai", "delhi", "gurgaon", "gurugram", "noida", "kolkata", "ahmedabad", "indore"],
    "pan-india": ["india", "bengaluru", "bangalore", "hyderabad", "mumbai", "pune", "chennai", "delhi", "gurgaon", "gurugram", "noida", "kolkata", "ahmedabad"],
    "remote": ["remote", "work from home", "wfh", "anywhere"],
}

SENIOR_TITLE_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|manager|mgr|director|head of|vp|vice president|"
    r"architect|chief|iii|iv|v|distinguished|fellow|specialist iii|scientist iii|scientist ii|"
    r"team lead|group lead|supervisor|superintendent)\b",
    re.IGNORECASE,
)

FRESHER_DISQUALIFY_EXP_RE = re.compile(
    r"\b([3-9]|1[0-9])\s*(\+|to|-|–)\s*([4-9]|1[0-9])?\s*years?\b|\bminimum\s+([3-9]|1[0-9])\s+years?\b|\b([3-9]|1[0-9])\+\s*yrs?\b",
    re.IGNORECASE,
)


def make_ssl_context() -> ssl.SSLContext:
    # 1. Prefer certifi if installed
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
    # 2. Check standard OS CA bundle locations (fixes macOS python.org builds)
    for cafile in (
        "/etc/ssl/cert.pem",
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/opt/homebrew/etc/openssl@3/cert.pem",
        "/usr/local/etc/openssl@3/cert.pem",
    ):
        if Path(cafile).exists():
            try:
                return ssl.create_default_context(cafile=cafile)
            except Exception:
                continue
    return ssl.create_default_context()


def _curl_fallback(
    url: str,
    method: str,
    payload: Optional[Dict[str, Any]],
    headers: Dict[str, str],
    timeout: int,
) -> Tuple[int, str, str]:
    curl_bin = shutil.which("curl")
    if not curl_bin:
        return 0, url, "SSL error in urllib and curl binary not found"
    cmd = [
        curl_bin,
        "-sS",
        "-L",
        "--max-time",
        str(timeout),
        "-X",
        method,
        "-w",
        "\n__JOBRADAR_STATUS__%{http_code}__JOBRADAR_URL__%{url_effective}",
    ]
    for k, v in headers.items():
        cmd.extend(["-H", f"{k}: {v}"])
    if payload is not None:
        cmd.extend(["--data", json.dumps(payload)])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 5)
        out = proc.stdout or ""
        marker = "\n__JOBRADAR_STATUS__"
        if marker in out:
            body, meta = out.rsplit(marker, 1)
            parts = meta.split("__JOBRADAR_URL__", 1)
            code = int(parts[0]) if parts[0].isdigit() else 0
            final_url = parts[1].strip() if len(parts) > 1 else url
            return code, final_url, body
        return 0, url, (proc.stderr or out)[:300]
    except Exception as e:
        return 0, url, str(e)


def http_request(
    url: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 18,
) -> Tuple[int, str, str]:
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
    }
    if headers:
        req_headers.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=make_ssl_context()) as resp:
            status = getattr(resp, "status", 200)
            final_url = resp.geturl()
            raw = resp.read().decode("utf-8", errors="replace")
            return status, final_url, raw
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            pass
        return e.code, url, body
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLError):
            return _curl_fallback(url, method, payload, req_headers, timeout)
        return 0, url, str(e)
    except ssl.SSLError:
        return _curl_fallback(url, method, payload, req_headers, timeout)
    except Exception as e:
        return 0, url, str(e)


def strip_html(text: str) -> str:
    if not text:
        return ""
    cleaned = html.unescape(text)
    cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def parse_iso_date(date_str: Optional[str]) -> Optional[dt.date]:
    if not date_str:
        return None
    s = str(date_str).strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


def parse_workday_posted_on(posted_on: str, today: dt.date) -> Tuple[Optional[int], Optional[str]]:
    if not posted_on:
        return None, None
    low = posted_on.lower().strip()
    if "today" in low:
        return 0, today.isoformat()
    if "yesterday" in low:
        return 1, (today - dt.timedelta(days=1)).isoformat()
    if "30+" in low:
        return 31, None
    m = re.search(r"(\d+)\s+day", low)
    if m:
        days = int(m.group(1))
        return days, (today - dt.timedelta(days=days)).isoformat()
    return None, None


def extract_json_ld_job(html_text: str) -> Optional[Dict[str, Any]]:
    blocks = re.findall(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html_text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    for raw in blocks:
        raw = raw.strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except Exception:
            continue
        candidates = parsed if isinstance(parsed, list) else [parsed]
        for obj in candidates:
            if not isinstance(obj, dict):
                continue
            if obj.get("@type") == "JobPosting":
                return obj
            if "@graph" in obj and isinstance(obj["@graph"], list):
                for item in obj["@graph"]:
                    if isinstance(item, dict) and item.get("@type") == "JobPosting":
                        return item
    return None


def verify_single_url(url: str) -> Dict[str, Any]:
    status, final_url, body = http_request(url, timeout=20)
    result: Dict[str, Any] = {
        "url": url,
        "final_url": final_url,
        "http_status": status,
        "ok": 200 <= status < 300,
        "job_posting": None,
    }
    if result["ok"]:
        jp = extract_json_ld_job(body)
        if jp:
            org = jp.get("hiringOrganization")
            org_name = org.get("name") if isinstance(org, dict) else org
            result["job_posting"] = {
                "title": jp.get("title"),
                "company": org_name,
                "datePosted": jp.get("datePosted"),
                "validThrough": jp.get("validThrough"),
                "employmentType": jp.get("employmentType"),
                "description_preview": strip_html(str(jp.get("description", "")))[:600],
            }
    else:
        result["error"] = body[:200]
    return result


def matches_location(job_loc: str, preferred_locations: List[str]) -> bool:
    if not preferred_locations:
        return True
    loc_low = (job_loc or "").lower()
    if not loc_low:
        return False
    for pref in preferred_locations:
        p = pref.strip().lower()
        if not p or p in ("any", "worldwide", "global"):
            return True
        aliases = CITY_ALIASES.get(p, [p])
        if any(a in loc_low for a in aliases):
            return True
    return False


def matches_experience(title: str, description: str, exp_mode: str) -> Tuple[bool, Optional[str]]:
    mode = (exp_mode or "any").lower()
    if mode in ("any", "all"):
        return True, None
    if mode in ("fresher", "0-1", "entry", "strict_fresher"):
        if SENIOR_TITLE_RE.search(title or ""):
            return False, "Senior/lead/manager title"
        if description and FRESHER_DISQUALIFY_EXP_RE.search(description):
            return False, "Requires 3+ years experience in JD"
        return True, None
    if mode in ("early", "1-3", "0-3"):
        if re.search(r"\b(principal|director|vp|vice president|head of|chief|distinguished)\b", title or "", re.I):
            return False, "Executive/Principal title"
        return True, None
    return True, None


def matches_keywords(text: str, include_kw: List[str], exclude_kw: List[str]) -> bool:
    low = (text or "").lower()
    for ex in exclude_kw:
        ex_s = ex.strip().lower()
        if ex_s and ex_s in low:
            return False
    if not include_kw:
        return True
    return any(kw.strip().lower() in low for kw in include_kw if kw.strip())


def scan_workday(
    source: Dict[str, Any],
    profile: Dict[str, Any],
    today: dt.date,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    base = source["base_url"].rstrip("/")
    tenant = source["tenant"]
    site = source["site"]
    company = source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])
    include_kw = profile.get("include_keywords", [])
    exclude_kw = profile.get("exclude_keywords", [])
    exp_mode = profile.get("experience_level", "fresher")

    endpoint = f"{base}/wday/cxs/{tenant}/{site}/jobs"
    search_terms = [""]
    # Narrow query by country if India/US/etc. is present to avoid huge global pagination
    country_hint = ""
    for loc in locations:
        if loc.strip().lower() in ("india", "pan-india", "bengaluru", "bangalore", "hyderabad", "mumbai", "navi mumbai", "pune", "chennai", "delhi ncr"):
            country_hint = "India"
            break
    if country_hint:
        search_terms = [country_hint]

    found: List[Dict[str, Any]] = []
    seen_paths = set()

    for term in search_terms:
        offset = 0
        limit = 20
        for _page in range(5):  # Up to 100 jobs per company
            payload = {"appliedFacets": {}, "limit": limit, "offset": offset, "searchText": term}
            status, _, raw = http_request(endpoint, method="POST", payload=payload, timeout=18)
            if status != 200:
                return found, f"HTTP {status} from Workday endpoint"
            try:
                data = json.loads(raw)
            except Exception as e:
                return found, f"JSON parse error: {e}"
            postings = data.get("jobPostings") or []
            if not postings:
                break

            for p in postings:
                ext_path = p.get("externalPath") or ""
                if not ext_path or ext_path in seen_paths:
                    continue
                seen_paths.add(ext_path)

                title = p.get("title") or ""
                loc_text = p.get("locationsText") or ""
                posted_on = p.get("postedOn") or ""
                age_days, posted_iso = parse_workday_posted_on(posted_on, today)

                if age_days is not None and age_days > max_days:
                    continue
                if not matches_location(loc_text, locations):
                    continue
                ok_exp, _ = matches_experience(title, "", exp_mode)
                if not ok_exp:
                    continue

                # Fetch full job detail for accurate JD / date / experience check
                detail_url = f"{base}/wday/cxs/{tenant}/{site}{ext_path}"
                d_status, _, d_raw = http_request(detail_url, timeout=15)
                desc_plain = ""
                req_id = (p.get("bulletFields") or [""])[0]
                exact_posted = posted_iso or posted_on
                apply_url = f"{base}/en-US/{site}{ext_path}"

                if d_status == 200:
                    try:
                        d_json = json.loads(d_raw)
                        info = d_json.get("jobPostingInfo") or {}
                        desc_plain = strip_html(info.get("jobDescription") or "")
                        req_id = info.get("jobReqId") or req_id
                        if info.get("startDate"):
                            exact_posted = info["startDate"]
                            d_obj = parse_iso_date(exact_posted)
                            if d_obj:
                                age_days = (today - d_obj).days
                                if age_days > max_days:
                                    continue
                        if info.get("externalUrl"):
                            apply_url = info["externalUrl"]
                    except Exception:
                        pass

                ok_exp2, _ = matches_experience(title, desc_plain, exp_mode)
                if not ok_exp2:
                    continue
                if not matches_keywords(f"{title} {desc_plain}", include_kw, exclude_kw):
                    continue

                found.append({
                    "company": company,
                    "title": title,
                    "req_id": str(req_id or ""),
                    "location": loc_text or "Not specified",
                    "posted_date": exact_posted or "Unknown",
                    "age_days": age_days,
                    "apply_url": apply_url,
                    "source": "Workday API",
                    "description_preview": desc_plain[:500],
                    "tier": "direct",
                })

            total = int(data.get("total") or 0)
            offset += limit
            if offset >= total:
                break

    return found, None


def scan_smartrecruiters(
    source: Dict[str, Any],
    profile: Dict[str, Any],
    today: dt.date,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    slug = source["company_slug"]
    company = source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])
    include_kw = profile.get("include_keywords", [])
    exclude_kw = profile.get("exclude_keywords", [])
    exp_mode = profile.get("experience_level", "fresher")

    country_param = ""
    for loc in locations:
        if loc.strip().lower() in ("india", "pan-india", "bengaluru", "bangalore", "hyderabad", "mumbai", "navi mumbai", "pune", "chennai", "delhi ncr"):
            country_param = "&country=in"
            break

    url = f"https://api.smartrecruiters.com/v1/companies/{urllib.parse.quote(slug)}/postings?limit=100{country_param}"
    status, _, raw = http_request(url, timeout=18)
    if status != 200:
        return [], f"HTTP {status} from SmartRecruiters API"

    try:
        data = json.loads(raw)
    except Exception as e:
        return [], f"JSON parse error: {e}"

    found: List[Dict[str, Any]] = []
    for item in data.get("content") or []:
        title = item.get("name") or ""
        loc_obj = item.get("location") or {}
        loc_parts = [loc_obj.get("city"), loc_obj.get("region"), loc_obj.get("country")]
        loc_text = ", ".join([str(x) for x in loc_parts if x])
        if loc_obj.get("remote"):
            loc_text = f"{loc_text} (Remote)".strip()

        rel_date_str = item.get("releasedDate") or ""
        d_obj = parse_iso_date(rel_date_str)
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue
        if not matches_location(loc_text, locations):
            continue
        ok_exp, _ = matches_experience(title, "", exp_mode)
        if not ok_exp:
            continue

        posting_id = item.get("id") or ""
        apply_url = f"https://jobs.smartrecruiters.com/{slug}/{posting_id}"
        desc_plain = ""
        ref_url = item.get("ref")
        if ref_url:
            d_status, _, d_raw = http_request(ref_url, timeout=15)
            if d_status == 200:
                try:
                    d_json = json.loads(d_raw)
                    if d_json.get("postingUrl"):
                        apply_url = d_json["postingUrl"]
                    sections = (d_json.get("jobAd") or {}).get("sections") or {}
                    parts = [
                        strip_html((sections.get(k) or {}).get("text") or "")
                        for k in ("jobDescription", "qualifications", "additionalInformation")
                    ]
                    desc_plain = " ".join([x for x in parts if x])
                except Exception:
                    pass

        ok_exp2, _ = matches_experience(title, desc_plain, exp_mode)
        if not ok_exp2:
            continue
        if not matches_keywords(f"{title} {desc_plain}", include_kw, exclude_kw):
            continue

        found.append({
            "company": company,
            "title": title,
            "req_id": str(posting_id),
            "location": loc_text or "Not specified",
            "posted_date": d_obj.isoformat() if d_obj else rel_date_str,
            "age_days": age_days,
            "apply_url": apply_url,
            "source": "SmartRecruiters API",
            "description_preview": desc_plain[:500],
            "tier": "direct",
        })

    return found, None


def scan_greenhouse(
    source: Dict[str, Any],
    profile: Dict[str, Any],
    today: dt.date,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    token = source["board_token"]
    company = source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])
    include_kw = profile.get("include_keywords", [])
    exclude_kw = profile.get("exclude_keywords", [])
    exp_mode = profile.get("experience_level", "fresher")

    url = f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(token)}/jobs?content=true"
    status, _, raw = http_request(url, timeout=18)
    if status != 200:
        return [], f"HTTP {status} from Greenhouse API"
    try:
        data = json.loads(raw)
    except Exception as e:
        return [], f"JSON parse error: {e}"

    found: List[Dict[str, Any]] = []
    for job in data.get("jobs") or []:
        title = job.get("title") or ""
        loc_text = (job.get("location") or {}).get("name") or ""
        updated = job.get("updated_at") or ""
        d_obj = parse_iso_date(updated)
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue
        if not matches_location(loc_text, locations):
            continue
        desc_plain = strip_html(job.get("content") or "")
        ok_exp, _ = matches_experience(title, desc_plain, exp_mode)
        if not ok_exp:
            continue
        if not matches_keywords(f"{title} {desc_plain}", include_kw, exclude_kw):
            continue

        found.append({
            "company": company,
            "title": title,
            "req_id": str(job.get("id") or ""),
            "location": loc_text or "Not specified",
            "posted_date": d_obj.isoformat() if d_obj else updated,
            "age_days": age_days,
            "apply_url": job.get("absolute_url") or "",
            "source": "Greenhouse API",
            "description_preview": desc_plain[:500],
            "tier": "direct",
        })
    return found, None


def scan_lever(
    source: Dict[str, Any],
    profile: Dict[str, Any],
    today: dt.date,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    slug = source["company_slug"]
    company = source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])
    include_kw = profile.get("include_keywords", [])
    exclude_kw = profile.get("exclude_keywords", [])
    exp_mode = profile.get("experience_level", "fresher")

    url = f"https://api.lever.co/v0/postings/{urllib.parse.quote(slug)}?mode=json"
    status, _, raw = http_request(url, timeout=18)
    if status != 200:
        return [], f"HTTP {status} from Lever API"
    try:
        items = json.loads(raw)
    except Exception as e:
        return [], f"JSON parse error: {e}"

    found: List[Dict[str, Any]] = []
    for job in items if isinstance(items, list) else []:
        title = job.get("text") or ""
        loc_text = (job.get("categories") or {}).get("location") or ""
        created_ms = job.get("createdAt")
        d_obj = dt.datetime.fromtimestamp(created_ms / 1000.0, tz=dt.timezone.utc).date() if created_ms else None
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue
        if not matches_location(loc_text, locations):
            continue
        desc_plain = job.get("descriptionPlain") or strip_html(job.get("description") or "")
        ok_exp, _ = matches_experience(title, desc_plain, exp_mode)
        if not ok_exp:
            continue
        if not matches_keywords(f"{title} {desc_plain}", include_kw, exclude_kw):
            continue

        found.append({
            "company": company,
            "title": title,
            "req_id": str(job.get("id") or ""),
            "location": loc_text or "Not specified",
            "posted_date": d_obj.isoformat() if d_obj else "Unknown",
            "age_days": age_days,
            "apply_url": job.get("hostedUrl") or "",
            "source": "Lever API",
            "description_preview": desc_plain[:500],
            "tier": "direct",
        })
    return found, None


def scan_wordpress_feed(
    source: Dict[str, Any],
    profile: Dict[str, Any],
    today: dt.date,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    api_url = source["api_url"]
    max_days = int(profile.get("max_age_days", 30))
    include_kw = profile.get("include_keywords", [])
    exclude_kw = profile.get("exclude_keywords", [])

    cutoff = (today - dt.timedelta(days=max_days)).isoformat() + "T00:00:00"
    sep = "&" if "?" in api_url else "?"
    url = f"{api_url}{sep}per_page=25&after={urllib.parse.quote(cutoff)}"
    status, _, raw = http_request(url, timeout=18)
    if status != 200:
        return [], f"HTTP {status} from WordPress API"
    try:
        posts = json.loads(raw)
    except Exception as e:
        return [], f"JSON parse error: {e}"

    leads: List[Dict[str, Any]] = []
    for post in posts if isinstance(posts, list) else []:
        title = strip_html((post.get("title") or {}).get("rendered") or "")
        excerpt = strip_html((post.get("excerpt") or {}).get("rendered") or "")
        d_obj = parse_iso_date(post.get("date"))
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue
        if not matches_keywords(f"{title} {excerpt}", include_kw, exclude_kw):
            continue
        leads.append({
            "source": source["company"],
            "title": title,
            "posted_date": d_obj.isoformat() if d_obj else str(post.get("date") or ""),
            "age_days": age_days,
            "reference_url": post.get("link") or "",
            "excerpt": excerpt[:300],
            "requires_official_verification": True,
        })
    return leads, None


def main() -> int:
    parser = argparse.ArgumentParser(description="Job Radar public ATS scanner")
    parser.add_argument("--profile", default=str(Path.home() / ".job-radar" / "profile.json"))
    parser.add_argument(
        "--presets",
        default=str(Path(__file__).resolve().parent.parent / "templates" / "industry_presets.json"),
    )
    parser.add_argument("--out", help="Write JSON scan output to this file")
    parser.add_argument("--verify-url", help="Verify a single job URL and extract JSON-LD JobPosting")
    args = parser.parse_args()

    if args.verify_url:
        res = verify_single_url(args.verify_url)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["ok"] else 1

    profile_path = Path(args.profile).expanduser()
    if not profile_path.exists():
        print(f"ERROR: Profile not found at {profile_path}", file=sys.stderr)
        return 2

    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    presets = json.loads(Path(args.presets).read_text(encoding="utf-8"))

    sector_key = profile.get("sector", "custom")
    sector_data = (presets.get("sectors") or {}).get(sector_key, {})

    ats_sources = list(sector_data.get("ats_sources") or []) + list(profile.get("custom_ats_sources") or [])
    browser_targets = list(sector_data.get("browser_targets") or []) + list(profile.get("custom_browser_targets") or [])

    today = dt.date.today()
    ats_matches: List[Dict[str, Any]] = []
    aggregator_leads: List[Dict[str, Any]] = []
    ats_audited_zero: List[str] = []
    ats_errors: List[Dict[str, str]] = []

    for src in ats_sources:
        stype = src.get("type")
        cname = src.get("company", "Unknown")
        if stype == "workday":
            items, err = scan_workday(src, profile, today)
        elif stype == "smartrecruiters":
            items, err = scan_smartrecruiters(src, profile, today)
        elif stype == "greenhouse":
            items, err = scan_greenhouse(src, profile, today)
        elif stype == "lever":
            items, err = scan_lever(src, profile, today)
        elif stype == "wordpress_feed":
            leads, err = scan_wordpress_feed(src, profile, today)
            if err:
                ats_errors.append({"company": cname, "error": err})
            else:
                aggregator_leads.extend(leads)
            continue
        else:
            continue

        if err:
            ats_errors.append({"company": cname, "error": err})
        elif items:
            ats_matches.extend(items)
        else:
            ats_audited_zero.append(cname)

    output = {
        "scanned_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "today": today.isoformat(),
        "profile_summary": {
            "profile_name": profile.get("profile_name", "Job Radar"),
            "sector": sector_key,
            "sector_label": sector_data.get("label", sector_key),
            "experience_level": profile.get("experience_level", "fresher"),
            "max_age_days": profile.get("max_age_days", 30),
            "locations": profile.get("locations", []),
            "include_keywords": profile.get("include_keywords", []),
            "exclude_keywords": profile.get("exclude_keywords", []),
        },
        "ats_matches": ats_matches,
        "aggregator_leads": aggregator_leads,
        "ats_audited_zero": ats_audited_zero,
        "ats_errors": ats_errors,
        "browser_fallback_targets": browser_targets,
    }

    text = json.dumps(output, indent=2, ensure_ascii=False)
    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        print(f"Wrote scan results to {out_path} ({len(ats_matches)} ATS matches, {len(aggregator_leads)} aggregator leads, {len(ats_audited_zero)} zero-match portals, {len(browser_targets)} browser targets)")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

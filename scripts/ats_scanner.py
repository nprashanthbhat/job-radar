#!/usr/bin/env python3
"""
Job Radar - Public Job-Board Scanner & Precision Filter (Python 3 stdlib only).

Connectors (sector-agnostic):
  - Workday CXS JSON API
  - SmartRecruiters public postings API
  - Greenhouse public boards API
  - Lever public postings API
  - Phenom People SSR JSON (Thermo Fisher, Danaher, Merck, Roche, etc.)
  - SAP SuccessFactors HTML (Syngene, Siemens, Biopharma/Enterprise sites)
  - Reliance Life Sciences HTML (careers.rellife.com)
  - WordPress REST feeds with outbound official-link HTTP 200 verification
  - Direct URL + schema.org JobPosting JSON-LD verifier (--verify-url)

Quality & precision engine (works across ALL industries):
  - Strips generic "About the Company" boilerplate before keyword matching
  - Blocks unrelated corporate functions (Audit, Payroll, HR, Legal, Sales, etc.)
    unless explicitly requested by the user's keywords
  - Checks explicit experience/degree requirements and classifies matches into
    `direct` (Strong Match) vs `caveat` (Check Details) with plain-English notes
  - Ranks results by title relevance, recency, and eligibility fit
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import http.cookiejar
import json
import re
import shutil
import ssl
import subprocess
import sys
import time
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
    "bengaluru": ["bengaluru", "bangalore", "blr", "karnataka", "karnātaka"],
    "bangalore": ["bengaluru", "bangalore", "blr", "karnataka", "karnātaka"],
    "mumbai": ["mumbai", "navi mumbai", "thane", "maharashtra", "dalc"],
    "navi mumbai": ["navi mumbai", "mumbai", "dalc"],
    "delhi ncr": ["delhi", "new delhi", "gurugram", "gurgaon", "noida", "faridabad", "manesar", "ncr"],
    "noida": ["noida", "greater noida", "delhi", "ncr"],
    "gurugram": ["gurugram", "gurgaon", "manesar", "ncr"],
    "hyderabad": ["hyderabad", "secunderabad", "telangana", "jadcherla"],
    "chennai": ["chennai", "tamil nadu"],
    "pune": ["pune", "maharashtra"],
    "kolkata": ["kolkata", "calcutta", "west bengal", "howrah", "salt lake"],
    "ahmedabad": ["ahmedabad", "gandhinagar", "gujarat"],
    "vadodara": ["vadodara", "baroda", "gujarat"],
    "surat": ["surat", "gujarat"],
    "indore": ["indore", "pithampur", "madhya pradesh"],
    "kochi": ["kochi", "cochin", "ernakulam", "kerala"],
    "coimbatore": ["coimbatore", "tamil nadu"],
    "jaipur": ["jaipur", "rajasthan"],
    "chandigarh": ["chandigarh", "mohali", "panchkula"],
    "visakhapatnam": ["visakhapatnam", "vizag", "andhra pradesh"],
    "nagpur": ["nagpur", "maharashtra"],
    "lucknow": ["lucknow", "uttar pradesh"],
    "bhubaneswar": ["bhubaneswar", "odisha"],
    "thiruvananthapuram": ["thiruvananthapuram", "trivandrum", "kerala"],
    "india": [
        "india", "bengaluru", "bangalore", "hyderabad", "mumbai", "navi mumbai", "dalc",
        "pune", "chennai", "delhi", "gurgaon", "gurugram", "noida", "manesar",
        "kolkata", "calcutta", "ahmedabad", "vadodara", "surat", "indore", "pithampur",
        "jadcherla", "kochi", "coimbatore", "jaipur", "chandigarh", "visakhapatnam",
        "nagpur", "lucknow", "bhubaneswar", "thiruvananthapuram", "gujarat", "maharashtra",
    ],
    "pan-india": [
        "india", "bengaluru", "bangalore", "hyderabad", "mumbai", "navi mumbai", "dalc",
        "pune", "chennai", "delhi", "gurgaon", "gurugram", "noida", "kolkata",
        "ahmedabad", "vadodara", "indore", "kochi", "coimbatore",
    ],
    "remote": ["remote", "work from home", "wfh", "anywhere"],
}

SENIOR_TITLE_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|leader|manager|mgr|director|head of|vp|vice president|"
    r"architect|chief|iii|iv|v|distinguished|fellow|scientist iii|scientist ii|specialist iii|"
    r"developer iii|engineer iii|team lead|team leader|group lead|supervisor|superintendent|partner)\b",
    re.IGNORECASE,
)

# Disqualifying experience patterns for strict fresher (0-1 yr) searches
HARD_EXP_3PLUS_RE = re.compile(
    r"\b([3-9]|1[0-9])\s*(\+|to|-)\s*([4-9]|1[0-9])?\s*(years?|yrs?)\b|"
    r"\b(minimum|at least|min\.?)\s+([2-9]|1[0-9])\s*(years?|yrs?)\b|"
    r"\b([3-9]|1[0-9])\+\s*(years?|yrs?)\b|"
    r"\b(2\s*(\+|to|-)\s*[4-9]|2\+)\s*(years?|yrs?)\b",
    re.IGNORECASE,
)

SOFT_EXP_1_2_RE = re.compile(
    r"\b(1\s*(to|-)\s*[2-4]|1\+|2\s*(years?|yrs?))\b",
    re.IGNORECASE,
)

FRESHER_POSITIVE_RE = re.compile(
    r"\b(fresher|freshers|0\s*(to|-)\s*[12]\s*(years?|yrs?)|0\s*(years?|yrs?)|"
    r"graduate engineer trainee|young professionals|entry[\s-]level|trainee|recent graduate|"
    r"campus hire|early career|no prior experience)\b",
    re.IGNORECASE,
)

ADVANCED_ONLY_DEGREE_RE = re.compile(
    r"\b(ph\.?d\.?\s*(required|only|mandatory|degree in)|m\.?d\.?\s*/?\s*mbbs|mbbs\s+required|"
    r"master'?s\s+degree\s+(required|mandatory|in\s+\w+\s+with)|m\.?sc\.?\s*/\s*m\.?pharm\s+(only|required)|"
    r"post\s*graduate\s*\(|education\s*requirement\s*:?\s*post\s*graduate)\b",
    re.IGNORECASE,
)

BSC_ONLY_RE = re.compile(r"\bb\.?sc\.?\b", re.IGNORECASE)
BTECH_OR_ENG_RE = re.compile(r"\b(b\.?tech|b\.?e\.?\b|engineering|bachelor'?s|graduate\s+or\s+post\s*graduate|degree/diploma)\b", re.IGNORECASE)

BACHELOR_ACCEPTED_RE = re.compile(
    r"\b(b\.?tech|b\.?e\.?\b|bachelor'?s|graduate\s+or\s+post\s*graduate|undergraduate|degree/diploma)\b",
    re.IGNORECASE,
)

BOILERPLATE_START_RE = re.compile(
    r"(about\s+(us|the\s+company|sartorius|agilent|danaher|thermo\s+fisher|merck|novonesis|illumina|qiagen|eurofins|als|syngene|roche)|"
    r"equal\s+opportunity\s+employer|eeo\s+statement|why\s+join\s+us|our\s+mission\s+is|"
    r"who\s+we\s+are\s*:|at\s+[A-Z][a-z]+,\s+we\s+believe\s+in\s+diversity)",
    re.IGNORECASE,
)

# Unrelated corporate titles blocked unless the user's include_keywords ask for them
UNRELATED_FUNCTION_GROUPS: List[Tuple[str, re.Pattern[str], List[str]]] = [
    ("Audit/Finance", re.compile(r"\b(auditor|accountant|accounting|payroll|tax\b|treasury|bookkeeper|accounts payable|accounts receivable|billing specialist|financial controller|costing|finance analyst|financial analyst)\b", re.I), ["audit", "finance", "account", "tax", "payroll"]),
    ("HR/Recruiting", re.compile(r"\b(recruiter|talent acquisition|talent partner|human resources|hrbp|people partner|compensation|benefits specialist)\b", re.I), ["hr", "human resource", "recruit", "talent"]),
    ("Legal/Trade", re.compile(r"\b(legal counsel|attorney|paralegal|advocate|customs|export control|trade compliance|rechtsreferendar|company secretary)\b", re.I), ["legal", "law", "customs", "trade", "patent", "ip"]),
    ("Procurement/Logistics", re.compile(r"\b(sourcing support|procurement|buyer\b|warehouse|logistics coordinator|import[\s/]export|freight|dispatch)\b", re.I), ["sourcing", "procurement", "supply chain", "logistics", "warehouse"]),
    ("Sales/Marketing", re.compile(r"\b(sales specialist|territory manager|medical representative|key account|account executive|field sales|business development|inside sales|marketing manager|telecaller|cold call)\b", re.I), ["sales", "marketing", "business development", "commercial", "account"]),
    ("Admin/Facilities", re.compile(r"\b(driver\b|receptionist|janitor|security guard|housekeeping|office boy|front desk|admin executive|canteen|cook\b)\b", re.I), ["admin", "facilities", "office"]),
    ("Non-Target IT/Software", re.compile(r"\b(sap\s+(fico|mm|sd|abap|basis)|salesforce\s+(admin|developer)|workday\s+consultant|oracle\s+erp|helpdesk|it service desk|desktop support|it product support|it infrastructure|cloud engineer|software engineer|software developer|frontend developer|backend developer|devops engineer|network engineer|cybersecurity)\b", re.I), ["sap", "salesforce", "erp", "it support", "software", "developer", "cloud", "devops", "backend", "frontend", "full stack", "cybersecurity"]),
    ("Test/Placeholder", re.compile(r"\b(do not apply|test\s+sourcing|dummy\s+req|pipeline\s+req)\b", re.I), []),
]

ACADEMIC_GOVT_POST_RE = re.compile(
    r"\b(jrf|junior research fellow|srf|senior research fellow|postdoc|postdoctoral|project associate-i|project assistant|"
    r"csir-|icmr|bric-|dbt\s+project|dst\s+project|iiser|iisc|iit\s+|nit\s+|central university|mahe\b|"
    r"ministry of|govt\s+internship|summer internship program|ph\.?d\.?\s+admission|"
    r"walk-in\s+for.*(university|institute|thsti|nipgr|iicb|ccmb|igib|ncbs|cdfd))\b",
    re.IGNORECASE,
)

SOCIAL_DOMAINS = (
    "biotecnika.org", "whatsapp.com", "t.me", "telegram.me", "youtube.com", "youtu.be",
    "instagram.com", "facebook.com", "twitter.com", "x.com", "play.google.com",
    "apps.apple.com", "pinterest.com", "reddit.com", "bit.ly",
)

GENERIC_INDUSTRY_WORDS = {
    "life science", "life sciences", "healthcare", "pharma", "pharmaceutical",
    "biotech", "biotechnology", "science", "engineering", "technology", "analytical",
}


def make_ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # type: ignore
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass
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
        curl_bin, "-sS", "-L", "--max-time", str(timeout), "-X", method,
        "-w", "\n__JOBRADAR_STATUS__%{http_code}__JOBRADAR_URL__%{url_effective}",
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


def strip_company_boilerplate(text: str) -> str:
    if not text:
        return ""
    # Trim generic company "About Us / EEO" sections when they appear after the first 250 chars
    m = BOILERPLATE_START_RE.search(text, pos=min(len(text), 220))
    if m:
        return text[:m.start()].strip()
    return text


def parse_any_date(date_str: Optional[str]) -> Optional[dt.date]:
    if not date_str:
        return None
    s = str(date_str).strip()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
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
    status, final_url, body = http_request(url, timeout=18)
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
            full_desc = strip_html(str(jp.get("description", "")))
            result["job_posting"] = {
                "title": jp.get("title"),
                "company": org_name,
                "datePosted": jp.get("datePosted"),
                "validThrough": jp.get("validThrough"),
                "employmentType": jp.get("employmentType"),
                "description_preview": full_desc[:600],
                "full_description": full_desc[:6000],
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


def is_unrelated_function(title: str, include_kw: List[str]) -> Optional[str]:
    inc_joined = " ".join(k.lower() for k in include_kw)
    for label, pattern, opt_in_words in UNRELATED_FUNCTION_GROUPS:
        if pattern.search(title or ""):
            if opt_in_words and any(w in inc_joined for w in opt_in_words):
                continue
            return label
    return None


def extract_eligibility_snippet(desc: str) -> str:
    if not desc:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+|\s*\|\s*", desc)
    picked = []
    for s in sentences:
        if re.search(r"\b(wages|compensation|equal opportunity|harassment|eeo|cookies|privacy policy)\b", s, re.I):
            continue
        if re.search(r"\b(b\.?tech|b\.?e\.?\b|bachelor|master|m\.?sc|m\.?tech|b\.?sc|degree|qualification|experience|fresher|years?|yrs?|diploma)\b", s, re.I):
            s_clean = s.strip()
            if 15 <= len(s_clean) <= 220:
                picked.append(s_clean)
            if len(picked) >= 2:
                break
    return " ".join(picked)[:300]


def evaluate_match(
    title: str,
    description: str,
    profile: Dict[str, Any],
    age_days: Optional[int],
    date_verified: bool = True,
) -> Tuple[bool, str, int, str, str, str]:
    """
    Evaluate a candidate job against user criteria (sector-agnostic).

    Returns:
      (accepted, tier ['direct'|'caveat'], score, match_reason, caveat_note, reject_reason)
    """
    include_kw = [k.strip().lower() for k in (profile.get("include_keywords") or []) if k.strip()]
    exclude_kw = [k.strip().lower() for k in (profile.get("exclude_keywords") or []) if k.strip()]
    exp_mode = (profile.get("experience_level") or "fresher").lower()
    degree_pref = (profile.get("degree") or "").lower()

    title_low = (title or "").lower()
    core_desc = strip_company_boilerplate(description or "")
    core_low = core_desc.lower()
    combined = f"{title_low} {core_low}"

    # 1. Explicit exclude keywords
    for ex in exclude_kw:
        if ex and ex in combined:
            return False, "", 0, "", "", f"Excluded keyword '{ex}'"

    # 2. Unrelated corporate department filter (Auditor, HR, Sales, Payroll, etc.)
    unrel = is_unrelated_function(title, include_kw)
    if unrel:
        return False, "", 0, "", "", f"Unrelated department ({unrel})"

    # 3. Experience-level hard check
    caveats: List[str] = []
    score = 0
    reasons: List[str] = []

    if exp_mode in ("fresher", "0-1", "entry", "strict_fresher"):
        if SENIOR_TITLE_RE.search(title or ""):
            return False, "", 0, "", "", "Senior/Lead/Manager title"
        if HARD_EXP_3PLUS_RE.search(core_desc):
            return False, "", 0, "", "", "Requires 2-3+ years experience"
        if FRESHER_POSITIVE_RE.search(combined):
            score += 25
            reasons.append("Fresher/entry-level eligible")
        elif SOFT_EXP_1_2_RE.search(core_desc):
            caveats.append("Mentions 1-2 yrs experience - confirm fresher fit")
            score += 5
        else:
            caveats.append("No explicit experience range stated - check eligibility")
    elif exp_mode in ("early", "1-3", "0-3"):
        if re.search(r"\b(principal|director|vp|vice president|head of|chief|distinguished)\b", title or "", re.I):
            return False, "", 0, "", "", "Executive/Director title"
        if re.search(r"\b([6-9]|1[0-9])\+\s*(years?|yrs?)\b", core_desc, re.I):
            return False, "", 0, "", "", "Requires 6+ years experience"

    # 4. Degree compatibility check (for Bachelor's/B.Tech users)
    wants_bachelor = any(w in degree_pref for w in ("b.tech", "btech", "b.e", "bachelor", "b.sc", "b.pharm"))
    wants_btech = any(w in degree_pref for w in ("b.tech", "btech", "b.e", "engineering"))
    if wants_bachelor and ADVANCED_ONLY_DEGREE_RE.search(core_desc) and not BACHELOR_ACCEPTED_RE.search(core_desc):
        return False, "", 0, "", "", "Requires Post Graduate/Master's/PhD only"
    if wants_btech and BSC_ONLY_RE.search(core_desc) and not BTECH_OR_ENG_RE.search(core_desc):
        caveats.append("Lists B.Sc. qualification - confirm B.Tech/B.E. eligibility")

    # 5. Keyword relevance (separate title match vs core body match; guard generic industry words!)
    def kw_variants(k: str) -> List[str]:
        out = [k]
        if k.endswith(" engineering"):
            stem = k[:-len(" engineering")].strip()
            out.append(f"{stem} engineer")
            if len(stem) >= 4:
                out.append(stem)
        elif k.endswith(" engineer"):
            stem = k[:-len(" engineer")].strip()
            out.append(f"{stem} engineering")
        return out

    title_hits = [k for k in include_kw if any(v in title_low for v in kw_variants(k))]
    specific_body_hits = [k for k in include_kw if k not in GENERIC_INDUSTRY_WORDS and any(v in core_low for v in kw_variants(k))]
    generic_body_hits = [k for k in include_kw if k in GENERIC_INDUSTRY_WORDS and k in core_low]

    if include_kw:
        if title_hits:
            score += 40 + min(15, len(title_hits) * 5)
            reasons.append(f"Title matches: {', '.join(title_hits[:2])}")
        elif specific_body_hits:
            score += 22 + min(15, len(specific_body_hits) * 4)
            reasons.append(f"Skills match: {', '.join(specific_body_hits[:3])}")
        elif generic_body_hits and FRESHER_POSITIVE_RE.search(combined):
            score += 12
            caveats.append(f"Broad industry match ({', '.join(generic_body_hits[:2])}) - review role scope")
        else:
            return False, "", 0, "", "", "No role/skill keyword match outside company boilerplate"

    # 6. Freshness & date verification score
    if not date_verified:
        caveats.append("Posting date not shown visibly on portal")
    elif age_days is not None:
        if age_days <= 3:
            score += 18
            reasons.append("Posted within 3 days")
        elif age_days <= 7:
            score += 14
            reasons.append("Posted this week")
        elif age_days <= 14:
            score += 8
        else:
            score += 3

    tier = "caveat" if caveats else "direct"
    return True, tier, score, " | ".join(reasons) or "Matched criteria", "; ".join(caveats), ""


def get_country_hint(locations: List[str]) -> str:
    indian_cities = set(CITY_ALIASES.get("india", [])) | set(CITY_ALIASES.keys()) - {"remote"}
    for loc in locations:
        low = loc.strip().lower()
        if low in indian_cities:
            return "India"
        if low in ("united states", "usa", "us"):
            return "United States"
        if low in ("united kingdom", "uk", "london"):
            return "United Kingdom"
        if low in ("singapore", "germany", "canada", "australia", "dubai", "uae"):
            return loc.strip()
    return ""


# ============================================================================
# CONNECTORS
# ============================================================================

def scan_workday(source: Dict[str, Any], profile: Dict[str, Any], today: dt.date) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
    base = source["base_url"].rstrip("/")
    tenant, site, company = source["tenant"], source["site"], source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])
    endpoint = f"{base}/wday/cxs/{tenant}/{site}/jobs"
    search_term = get_country_hint(locations)

    found: List[Dict[str, Any]] = []
    screened: List[str] = []
    seen_paths = set()

    offset = 0
    limit = 20
    for _ in range(4):
        payload = {"appliedFacets": {}, "limit": limit, "offset": offset, "searchText": search_term}
        status, _, raw = http_request(endpoint, method="POST", payload=payload, timeout=18)
        if status != 200:
            return found, screened, f"HTTP {status} from Workday"
        try:
            data = json.loads(raw)
        except Exception as e:
            return found, screened, f"JSON parse error: {e}"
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
            # Fast pre-check on title before fetching detail JSON
            if is_unrelated_function(title, profile.get("include_keywords", [])):
                continue
            if (profile.get("experience_level") or "fresher").lower() in ("fresher", "0-1") and SENIOR_TITLE_RE.search(title):
                continue

            detail_url = f"{base}/wday/cxs/{tenant}/{site}{ext_path}"
            d_status, _, d_raw = http_request(detail_url, timeout=15)
            desc_plain = ""
            req_id = (p.get("bulletFields") or [""])[0]
            exact_posted = posted_iso or posted_on
            apply_url = f"{base}/en-US/{site}{ext_path}"

            if d_status == 200:
                try:
                    info = (json.loads(d_raw) or {}).get("jobPostingInfo") or {}
                    desc_plain = strip_html(info.get("jobDescription") or "")
                    req_id = info.get("jobReqId") or req_id
                    if info.get("startDate"):
                        exact_posted = info["startDate"]
                        d_obj = parse_any_date(exact_posted)
                        if d_obj:
                            age_days = (today - d_obj).days
                            if age_days > max_days:
                                continue
                    if info.get("externalUrl"):
                        apply_url = info["externalUrl"]
                except Exception:
                    pass

            ok, tier, score, reason, caveat, rej = evaluate_match(title, desc_plain, profile, age_days, date_verified=bool(exact_posted))
            if not ok:
                screened.append(f"{company} - {title}: {rej}")
                continue

            found.append({
                "company": company,
                "title": title,
                "req_id": str(req_id or ""),
                "location": loc_text or "Not specified",
                "posted_date": exact_posted or "Recent",
                "age_days": age_days,
                "apply_url": apply_url,
                "source": "Workday",
                "tier": tier,
                "score": score,
                "match_reason": reason,
                "caveat": caveat,
                "eligibility": extract_eligibility_snippet(desc_plain),
                "description_preview": strip_company_boilerplate(desc_plain)[:450],
            })

        total = int(data.get("total") or 0)
        offset += limit
        if offset >= total:
            break

    return found, screened, None


def scan_phenom(source: Dict[str, Any], profile: Dict[str, Any], today: dt.date) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
    """
    Query Phenom People career sites (Thermo Fisher, Danaher, Merck, Roche, etc.)
    using session cookie + CSRF token against POST /widgets sorted by postedDate
    descending with exact country facet filtering, then verify candidates via JSON-LD.
    """
    base = source["base_url"].rstrip("/")
    search_path = source.get("search_path", "/global/en/search-results")
    company = source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])
    country_hint = get_country_hint(locations)
    max_pages = int(source.get("max_pages", 2))  # 2 x 50 = 100 newest jobs

    found: List[Dict[str, Any]] = []
    screened: List[str] = []
    seen_ids = set()

    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cj),
        urllib.request.HTTPSHandler(context=make_ssl_context()),
    )
    try:
        init_req = urllib.request.Request(f"{base}{search_path}", headers={"User-Agent": USER_AGENT})
        init_html = opener.open(init_req, timeout=18).read().decode("utf-8", errors="replace")
    except Exception as e:
        return found, screened, f"Phenom session init failed: {e}"

    csrf_m = re.search(r'csrfToken["\']?\s*[:=]\s*["\']([^"\']+)["\']', init_html)
    csrf_token = csrf_m.group(1) if csrf_m else ""

    for page_idx in range(max_pages):
        offset = page_idx * 50
        selected_fields: Dict[str, List[str]] = {}
        if country_hint:
            selected_fields["country"] = [country_hint]

        payload = {
            "lang": "en_global",
            "deviceType": "desktop",
            "country": "global",
            "pageName": "search-results",
            "ddoKey": "refineSearch",
            "sortBy": "Most recent",
            "subsearch": "",
            "from": offset,
            "jobs": True,
            "counts": False,
            "all_fields": ["country", "category"],
            "size": 50,
            "clearAll": False,
            "jdsource": "facets",
            "isSliderEnable": False,
            "pageId": "page11",
            "siteType": "external",
            "keywords": "",
            "global": True,
            "selected_fields": selected_fields,
            "sort": {"order": "desc", "field": "postedDate"},
        }
        hdrs = {
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Referer": f"{base}{search_path}",
        }
        if csrf_token:
            hdrs["x-csrf-token"] = csrf_token

        try:
            w_req = urllib.request.Request(
                f"{base}/widgets",
                data=json.dumps(payload).encode("utf-8"),
                headers=hdrs,
                method="POST",
            )
            w_raw = opener.open(w_req, timeout=18).read().decode("utf-8", errors="replace")
            w_data = json.loads(w_raw)
        except Exception as e:
            if page_idx == 0:
                return found, screened, f"Phenom widgets query failed: {e}"
            break

        jobs = ((w_data.get("refineSearch") or {}).get("data") or {}).get("jobs") or []
        if not jobs:
            break

        hit_old_jobs = 0
        for j in jobs:
            req_id = str(j.get("reqId") or j.get("jobId") or "")
            if not req_id or req_id in seen_ids:
                continue
            seen_ids.add(req_id)

            title = str(j.get("title") or "").strip()
            loc_text = str(j.get("cityStateCountry") or j.get("location") or j.get("country") or "")
            posted_raw = str(j.get("postedDate") or "")
            d_obj = parse_any_date(posted_raw)
            age_days = (today - d_obj).days if d_obj else None

            if age_days is not None and age_days > max_days:
                hit_old_jobs += 1
                continue
            if not matches_location(loc_text, locations):
                continue
            if is_unrelated_function(title, profile.get("include_keywords", [])):
                continue
            if (profile.get("experience_level") or "fresher").lower() in ("fresher", "0-1") and SENIOR_TITLE_RE.search(title):
                continue

            slug = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-")
            detail_url = f"{base}/global/en/job/{urllib.parse.quote(req_id)}/{urllib.parse.quote(slug)}"
            teaser = strip_html(str(j.get("descriptionTeaser") or ""))
            cat_text = str(j.get("category") or "")
            # Fast pre-filter before making a per-job HTTP call (keeps scans fast!)
            inc_kw = [k.strip().lower() for k in (profile.get("include_keywords") or []) if k.strip()]
            pre_blob = f"{title} {teaser} {cat_text}".lower()
            if inc_kw:
                pre_hit = any(k in pre_blob for k in inc_kw) or bool(
                    re.search(r"\b(fresher|trainee|graduate|instructor|scientist|biotech|microbiolog|biolog|safety reporting|analyst|research associate|engineer i\b|scientist i\b)\b", title.lower())
                )
                if not pre_hit:
                    continue

            desc_plain = teaser
            verified_date = d_obj.isoformat() if d_obj else posted_raw[:10]
            opco = str(j.get("company") or j.get("brand") or "").strip()
            disp_company = f"{opco} ({company})" if opco and opco.lower() != company.lower() else company

            v = verify_single_url(detail_url)
            if v["ok"] and v.get("job_posting"):
                jp = v["job_posting"]
                if jp.get("full_description") or jp.get("description_preview"):
                    desc_plain = jp.get("full_description") or jp["description_preview"]
                if jp.get("datePosted"):
                    jp_d = parse_any_date(jp["datePosted"])
                    if jp_d:
                        age_days = (today - jp_d).days
                        verified_date = jp_d.isoformat()
                        if age_days > max_days:
                            continue
                detail_url = v["final_url"]
            elif not v["ok"]:
                continue

            ok, tier, score, reason, caveat, rej = evaluate_match(title, desc_plain, profile, age_days, date_verified=bool(verified_date))
            if not ok:
                screened.append(f"{disp_company} - {title}: {rej}")
                continue

            found.append({
                "company": disp_company,
                "title": title,
                "req_id": req_id,
                "location": loc_text or "Not specified",
                "posted_date": verified_date or "Recent",
                "age_days": age_days,
                "apply_url": detail_url,
                "source": "Official Career Site",
                "tier": tier,
                "score": score,
                "match_reason": reason,
                "caveat": caveat,
                "eligibility": extract_eligibility_snippet(desc_plain),
                "description_preview": strip_company_boilerplate(desc_plain)[:450],
            })

        if hit_old_jobs >= len(jobs):
            break

    return found, screened, None


def scan_rellife(source: Dict[str, Any], profile: Dict[str, Any], today: dt.date) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
    """Direct parser for Reliance Life Sciences (careers.rellife.com/frmJobSearch.aspx)."""
    url = source.get("url", "https://careers.rellife.com/frmJobSearch.aspx")
    company = source.get("company", "Reliance Life Sciences")
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])

    st, _, body = http_request(url, timeout=18)
    if st != 200:
        return [], [], f"HTTP {st} from Reliance portal"

    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.I | re.S)
    found: List[Dict[str, Any]] = []
    screened: List[str] = []

    for row in rows:
        if "frmJobSearch.aspx?JBTITLE=" not in row:
            continue
        link_m = re.search(r'href=["\'](frmJobSearch\.aspx\?JBTITLE=[^"\']+)["\']', row, re.I)
        tds = [strip_html(td) for td in re.findall(r"<td[^>]*>(.*?)</td>", row, re.I | re.S)]
        if not link_m or len(tds) < 5:
            continue

        raw_title = tds[1]
        dept = tds[2]
        loc_text = tds[3]
        date_str = tds[4]

        d_obj = parse_any_date(date_str)
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue
        if not matches_location(f"{loc_text}, India", locations):
            continue

        req_m = re.search(r"\(\s*(\d+)\s*\)", raw_title)
        req_id = req_m.group(1) if req_m else ""
        title = re.sub(r"\s*\(\s*\d+\s*\)\s*", "", raw_title).strip()
        if (profile.get("experience_level") or "fresher").lower() in ("fresher", "0-1") and SENIOR_TITLE_RE.search(title):
            continue

        detail_url = "https://careers.rellife.com/" + html.unescape(link_m.group(1))
        d_st, _, d_body = http_request(detail_url, timeout=15)
        desc_plain = f"{dept}. "
        if d_st == 200:
            # Slice past page navbar/JS warning directly to the job details block
            start_idx = d_body.find("Posted Date")
            if start_idx == -1:
                start_idx = d_body.find("Job Description")
            body_slice = d_body[start_idx:] if start_idx != -1 else d_body
            end_idx = body_slice.find("Copyright")
            if end_idx != -1:
                body_slice = body_slice[:end_idx]
            desc_plain += strip_html(body_slice)

        ok, tier, score, reason, caveat, rej = evaluate_match(title, desc_plain, profile, age_days, date_verified=bool(d_obj))
        if not ok:
            screened.append(f"{company} - {title}: {rej}")
            continue

        found.append({
            "company": company,
            "title": f"{title} ({dept})" if dept and dept.lower() not in title.lower() else title,
            "req_id": req_id,
            "location": f"{loc_text}, India" if "india" not in loc_text.lower() else loc_text,
            "posted_date": d_obj.isoformat() if d_obj else date_str,
            "age_days": age_days,
            "apply_url": detail_url,
            "source": "Official Career Site",
            "tier": tier,
            "score": score,
            "match_reason": reason,
            "caveat": caveat,
            "eligibility": extract_eligibility_snippet(desc_plain),
            "description_preview": strip_company_boilerplate(desc_plain)[:450],
        })

    return found, screened, None


def scan_successfactors(source: Dict[str, Any], profile: Dict[str, Any], today: dt.date) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
    """Direct HTML parser for SAP SuccessFactors Career Site Builder portals (e.g. Syngene)."""
    base = source["base_url"].rstrip("/")
    company = source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])
    hint = get_country_hint(locations)

    qs = urllib.parse.urlencode({
        "createNewAlert": "false",
        "q": "",
        "locationsearch": hint,
        "sortColumn": "referencedate",
        "sortDirection": "desc",
    })
    st, _, body = http_request(f"{base}/search/?{qs}", timeout=18)
    if st != 200:
        return [], [], f"HTTP {st} from SuccessFactors"

    rows = re.findall(r'<tr[^>]*class=["\'][^"\']*data-row[^"\']*["\'][^>]*>(.*?)</tr>', body, re.I | re.S)
    found: List[Dict[str, Any]] = []
    screened: List[str] = []

    for row in rows:
        link_m = re.search(r'<a[^>]+href=["\']([^"\']+/job/[^"\']+)["\'][^>]*>(.*?)</a>', row, re.I | re.S)
        if not link_m:
            continue
        href = html.unescape(link_m.group(1))
        title = strip_html(link_m.group(2))
        loc_m = re.search(r'class=["\'][^"\']*jobLocation[^"\']*["\'][^>]*>(.*?)</span>', row, re.I | re.S)
        date_m = re.search(r'class=["\'][^"\']*jobDate[^"\']*["\'][^>]*>(.*?)</span>', row, re.I | re.S)
        loc_text = strip_html(loc_m.group(1)) if loc_m else hint
        date_str = strip_html(date_m.group(1)) if date_m else ""

        d_obj = parse_any_date(date_str)
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue
        if not matches_location(loc_text, locations):
            continue
        if is_unrelated_function(title, profile.get("include_keywords", [])):
            continue
        if (profile.get("experience_level") or "fresher").lower() in ("fresher", "0-1") and SENIOR_TITLE_RE.search(title):
            continue

        detail_url = href if href.startswith("http") else f"{base}{href}"
        d_st, _, d_body = http_request(detail_url, timeout=15)
        desc_plain = strip_html(d_body) if d_st == 200 else ""
        req_m = re.search(r"/(\d+)/?$", detail_url)
        req_id = req_m.group(1) if req_m else ""

        ok, tier, score, reason, caveat, rej = evaluate_match(title, desc_plain, profile, age_days, date_verified=bool(d_obj))
        if not ok:
            screened.append(f"{company} - {title}: {rej}")
            continue

        found.append({
            "company": company,
            "title": title,
            "req_id": req_id,
            "location": loc_text or "Not specified",
            "posted_date": d_obj.isoformat() if d_obj else date_str,
            "age_days": age_days,
            "apply_url": detail_url,
            "source": "Official Career Site",
            "tier": tier,
            "score": score,
            "match_reason": reason,
            "caveat": caveat,
            "eligibility": extract_eligibility_snippet(desc_plain),
            "description_preview": strip_company_boilerplate(desc_plain)[:450],
        })

    return found, screened, None


def scan_smartrecruiters(source: Dict[str, Any], profile: Dict[str, Any], today: dt.date) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
    slug, company = source["company_slug"], source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])
    country_param = "&country=in" if get_country_hint(locations) == "India" else ""

    url = f"https://api.smartrecruiters.com/v1/companies/{urllib.parse.quote(slug)}/postings?limit=100{country_param}"
    status, _, raw = http_request(url, timeout=18)
    if status != 200:
        return [], [], f"HTTP {status} from SmartRecruiters"
    try:
        data = json.loads(raw)
    except Exception as e:
        return [], [], f"JSON parse error: {e}"

    found: List[Dict[str, Any]] = []
    screened: List[str] = []
    for item in data.get("content") or []:
        title = item.get("name") or ""
        loc_obj = item.get("location") or {}
        loc_text = ", ".join(str(x) for x in (loc_obj.get("city"), loc_obj.get("region"), loc_obj.get("country")) if x)
        if loc_obj.get("remote"):
            loc_text = f"{loc_text} (Remote)".strip()

        d_obj = parse_any_date(item.get("releasedDate"))
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue
        if not matches_location(loc_text, locations):
            continue
        if is_unrelated_function(title, profile.get("include_keywords", [])):
            continue
        if (profile.get("experience_level") or "fresher").lower() in ("fresher", "0-1") and SENIOR_TITLE_RE.search(title):
            continue

        posting_id = str(item.get("id") or "")
        apply_url = f"https://jobs.smartrecruiters.com/{slug}/{posting_id}"
        desc_plain = ""
        if item.get("ref"):
            d_st, _, d_raw = http_request(item["ref"], timeout=15)
            if d_st == 200:
                try:
                    d_json = json.loads(d_raw)
                    if d_json.get("postingUrl"):
                        apply_url = d_json["postingUrl"]
                    sections = (d_json.get("jobAd") or {}).get("sections") or {}
                    desc_plain = " ".join(
                        strip_html((sections.get(k) or {}).get("text") or "")
                        for k in ("jobDescription", "qualifications", "additionalInformation")
                    ).strip()
                except Exception:
                    pass

        ok, tier, score, reason, caveat, rej = evaluate_match(title, desc_plain, profile, age_days, date_verified=bool(d_obj))
        if not ok:
            screened.append(f"{company} - {title}: {rej}")
            continue

        found.append({
            "company": company,
            "title": title,
            "req_id": posting_id,
            "location": loc_text or "Not specified",
            "posted_date": d_obj.isoformat() if d_obj else "Recent",
            "age_days": age_days,
            "apply_url": apply_url,
            "source": "SmartRecruiters",
            "tier": tier,
            "score": score,
            "match_reason": reason,
            "caveat": caveat,
            "eligibility": extract_eligibility_snippet(desc_plain),
            "description_preview": strip_company_boilerplate(desc_plain)[:450],
        })
    return found, screened, None


def scan_greenhouse(source: Dict[str, Any], profile: Dict[str, Any], today: dt.date) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
    token, company = source["board_token"], source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])

    url = f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(token)}/jobs?content=true"
    status, _, raw = http_request(url, timeout=18)
    if status != 200:
        return [], [], f"HTTP {status} from Greenhouse"
    try:
        data = json.loads(raw)
    except Exception as e:
        return [], [], f"JSON parse error: {e}"

    found: List[Dict[str, Any]] = []
    screened: List[str] = []
    for job in data.get("jobs") or []:
        title = job.get("title") or ""
        loc_text = (job.get("location") or {}).get("name") or ""
        d_obj = parse_any_date(job.get("updated_at"))
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue
        if not matches_location(loc_text, locations):
            continue
        desc_plain = strip_html(job.get("content") or "")
        ok, tier, score, reason, caveat, rej = evaluate_match(title, desc_plain, profile, age_days, date_verified=bool(d_obj))
        if not ok:
            screened.append(f"{company} - {title}: {rej}")
            continue

        found.append({
            "company": company,
            "title": title,
            "req_id": str(job.get("id") or ""),
            "location": loc_text or "Not specified",
            "posted_date": d_obj.isoformat() if d_obj else "Recent",
            "age_days": age_days,
            "apply_url": job.get("absolute_url") or "",
            "source": "Greenhouse",
            "tier": tier,
            "score": score,
            "match_reason": reason,
            "caveat": caveat,
            "eligibility": extract_eligibility_snippet(desc_plain),
            "description_preview": strip_company_boilerplate(desc_plain)[:450],
        })
    return found, screened, None


def scan_lever(source: Dict[str, Any], profile: Dict[str, Any], today: dt.date) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
    slug, company = source["company_slug"], source["company"]
    max_days = int(profile.get("max_age_days", 30))
    locations = profile.get("locations", [])

    url = f"https://api.lever.co/v0/postings/{urllib.parse.quote(slug)}?mode=json"
    status, _, raw = http_request(url, timeout=18)
    if status != 200:
        return [], [], f"HTTP {status} from Lever"
    try:
        items = json.loads(raw)
    except Exception as e:
        return [], [], f"JSON parse error: {e}"

    found: List[Dict[str, Any]] = []
    screened: List[str] = []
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
        ok, tier, score, reason, caveat, rej = evaluate_match(title, desc_plain, profile, age_days, date_verified=bool(d_obj))
        if not ok:
            screened.append(f"{company} - {title}: {rej}")
            continue

        found.append({
            "company": company,
            "title": title,
            "req_id": str(job.get("id") or ""),
            "location": loc_text or "Not specified",
            "posted_date": d_obj.isoformat() if d_obj else "Recent",
            "age_days": age_days,
            "apply_url": job.get("hostedUrl") or "",
            "source": "Lever",
            "tier": tier,
            "score": score,
            "match_reason": reason,
            "caveat": caveat,
            "eligibility": extract_eligibility_snippet(desc_plain),
            "description_preview": strip_company_boilerplate(desc_plain)[:450],
        })
    return found, screened, None


def scan_wordpress_feed(source: Dict[str, Any], profile: Dict[str, Any], today: dt.date) -> Tuple[List[Dict[str, Any]], List[str], Optional[str]]:
    """
    Scan a WordPress job feed (e.g., BioTecNika):
    - Filters out academic/university/govt JRF notices unless user asked for them
    - Extracts real outbound company apply URLs & HR emails from full post HTML
    - Live-checks outbound URLs (HTTP 200) to automatically drop 404/closed posts
    """
    api_url = source["api_url"]
    source_name = source["company"]
    max_days = int(profile.get("max_age_days", 30))
    inc_joined = " ".join(k.lower() for k in (profile.get("include_keywords") or []))
    wants_academic = any(w in inc_joined for w in ("jrf", "srf", "fellowship", "govt", "university", "internship", "csir", "academic"))

    cutoff = (today - dt.timedelta(days=max_days)).isoformat() + "T00:00:00"
    sep = "&" if "?" in api_url else "?"
    url = f"{api_url}{sep}per_page=30&after={urllib.parse.quote(cutoff)}"
    status, _, raw = http_request(url, timeout=18)
    if status != 200:
        return [], [], f"HTTP {status} from feed"
    try:
        posts = json.loads(raw)
    except Exception as e:
        return [], [], f"JSON parse error: {e}"

    verified_leads: List[Dict[str, Any]] = []
    screened: List[str] = []

    for post in posts if isinstance(posts, list) else []:
        title = strip_html((post.get("title") or {}).get("rendered") or "")
        content_html = (post.get("content") or {}).get("rendered") or ""
        content_plain = strip_html(content_html)
        d_obj = parse_any_date(post.get("date"))
        age_days = (today - d_obj).days if d_obj else None
        if age_days is not None and age_days > max_days:
            continue

        # Filter academic/govt JRF notices for private-company job seekers
        if not wants_academic and ACADEMIC_GOVT_POST_RE.search(f"{title} {content_plain[:400]}"):
            screened.append(f"{source_name} - {title[:60]}: Academic/govt project post")
            continue

        ok, tier, score, reason, caveat, rej = evaluate_match(title, content_plain, profile, age_days, date_verified=bool(d_obj))
        if not ok:
            continue

        # Extract outbound company URLs and HR email addresses
        raw_links = re.findall(r'href=["\'](https?://[^"\']+)["\']', content_html, re.I)
        ext_links = [
            html.unescape(l) for l in raw_links
            if not any(sd in l.lower() for sd in SOCIAL_DOMAINS) and not l.lower().endswith((".jpg", ".png", ".jpeg", ".webp"))
        ]
        # Prefer actual job/apply links over disclosure/homepage links
        ext_links.sort(key=lambda u: (0 if any(x in u.lower() for x in ("job", "career", "apply", "workday", "greenhouse", "lever", "linkedin.com/posts", "linkedin.com/jobs", "rellife", "danaher", "smartrecruiters")) else 1))
        emails = [
            e for e in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", content_plain)
            if "biotecnika.org" not in e.lower()
        ]

        apply_url = post.get("link") or ""
        apply_note = f"Via {source_name}"
        link_verified = False

        if ext_links:
            cand_url = ext_links[0]
            # Live-check outbound company URL (skip LinkedIn auth walls cleanly)
            if "linkedin.com" in cand_url.lower():
                apply_url = cand_url
                apply_note = "LinkedIn HR post"
                link_verified = True
            else:
                v = verify_single_url(cand_url)
                if not v["ok"]:
                    screened.append(f"{source_name} - {title[:60]}: Outbound link returned HTTP {v['http_status']} (closed)")
                    continue
                apply_url = v["final_url"]
                apply_note = "Verified live company link"
                link_verified = True
        elif emails:
            apply_url = f"mailto:{emails[0]}"
            apply_note = f"Direct HR email: {emails[0]}"
            link_verified = True

        full_caveat = caveat
        if not link_verified:
            full_caveat = (full_caveat + "; " if full_caveat else "") + "Verify official apply link inside post"

        verified_leads.append({
            "company": source_name,
            "title": title,
            "req_id": "",
            "location": get_country_hint(profile.get("locations", [])) or "India",
            "posted_date": d_obj.isoformat() if d_obj else "Recent",
            "age_days": age_days,
            "apply_url": apply_url,
            "reference_url": post.get("link") or "",
            "source": apply_note,
            "tier": "caveat" if full_caveat else tier,
            "score": score,
            "match_reason": reason,
            "caveat": full_caveat,
            "eligibility": extract_eligibility_snippet(content_plain),
            "description_preview": strip_company_boilerplate(content_plain)[:350],
            "excerpt": strip_company_boilerplate(content_plain)[:280],
        })

    return verified_leads, screened, None


def main() -> int:
    parser = argparse.ArgumentParser(description="Job Radar public job-board scanner")
    parser.add_argument("--profile", default=str(Path.home() / ".job-radar" / "profile.json"))
    parser.add_argument(
        "--presets",
        default=str(Path(__file__).resolve().parent.parent / "templates" / "industry_presets.json"),
    )
    parser.add_argument("--out", help="Write JSON scan output to this file")
    parser.add_argument("--progress-file", help="Optional JSON file updated live with scan progress")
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
    all_sectors = presets.get("sectors") or {}
    sector_data = all_sectors.get(sector_key, {})

    ats_sources = list(sector_data.get("ats_sources") or []) + list(profile.get("custom_ats_sources") or [])
    browser_targets = list(sector_data.get("browser_targets") or []) + list(profile.get("custom_browser_targets") or [])

    # Never scan 0 sites: if 'all' or 'custom' has no direct ATS sources, pool all unique built-in portals
    if not ats_sources:
        seen_src = set()
        for sk, sdata in all_sectors.items():
            for src in sdata.get("ats_sources") or []:
                key = (src.get("type"), src.get("company"))
                if key not in seen_src:
                    seen_src.add(key)
                    ats_sources.append(src)
    if not browser_targets:
        seen_bt = set()
        for sk, sdata in all_sectors.items():
            for bt in sdata.get("browser_targets") or []:
                key = bt.get("company")
                if key not in seen_bt:
                    seen_bt.add(key)
                    browser_targets.append(bt)

    today = dt.date.today()
    ats_matches: List[Dict[str, Any]] = []
    aggregator_leads: List[Dict[str, Any]] = []
    ats_audited_zero: List[str] = []
    screened_out: List[str] = []
    ats_errors: List[Dict[str, str]] = []

    progress_path = Path(args.progress_file).expanduser() if args.progress_file else None
    total_sources = len(ats_sources)
    t_start = time.monotonic()

    def write_progress(completed: int, current_name: str, running: bool = True) -> None:
        if not progress_path:
            return
        elapsed = max(0.1, time.monotonic() - t_start)
        pct = 100 if not running else (int((completed / total_sources) * 100) if total_sources else 100)
        if not running:
            eta = 0
        elif completed > 0:
            avg_per_site = elapsed / completed
            eta = max(1, int(round(avg_per_site * (total_sources - completed))))
        else:
            eta = max(5, total_sources * 4)
        snap = {
            "running": running,
            "completed": completed,
            "total": total_sources,
            "percent": min(99, pct) if running else 100,
            "current_company": current_name,
            "matches_so_far": len(ats_matches),
            "leads_so_far": len(aggregator_leads),
            "elapsed_seconds": int(round(elapsed)),
            "eta_seconds": eta,
        }
        try:
            progress_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_p = progress_path.with_suffix(".tmp")
            tmp_p.write_text(json.dumps(snap), encoding="utf-8")
            tmp_p.replace(progress_path)
        except Exception:
            pass

    for idx, src in enumerate(ats_sources):
        stype = src.get("type")
        cname = src.get("company", "Unknown")
        write_progress(idx, cname, running=True)
        if stype == "workday":
            items, rej, err = scan_workday(src, profile, today)
        elif stype == "phenom":
            items, rej, err = scan_phenom(src, profile, today)
        elif stype == "rellife":
            items, rej, err = scan_rellife(src, profile, today)
        elif stype == "successfactors":
            items, rej, err = scan_successfactors(src, profile, today)
        elif stype == "smartrecruiters":
            items, rej, err = scan_smartrecruiters(src, profile, today)
        elif stype == "greenhouse":
            items, rej, err = scan_greenhouse(src, profile, today)
        elif stype == "lever":
            items, rej, err = scan_lever(src, profile, today)
        elif stype == "wordpress_feed":
            leads, rej, err = scan_wordpress_feed(src, profile, today)
            screened_out.extend(rej)
            if err:
                ats_errors.append({"company": cname, "error": err})
            else:
                aggregator_leads.extend(leads)
            continue
        else:
            continue

        screened_out.extend(rej)
        if err:
            ats_errors.append({"company": cname, "error": err})
        elif items:
            ats_matches.extend(items)
        else:
            ats_audited_zero.append(cname)

    write_progress(total_sources, "Done", running=False)

    # Sort matches by tier (direct first), then relevance score descending, then newest first
    ats_matches.sort(key=lambda j: (0 if j.get("tier") == "direct" else 1, -int(j.get("score") or 0), int(j.get("age_days") if j.get("age_days") is not None else 99)))
    aggregator_leads.sort(key=lambda j: (0 if j.get("tier") == "direct" else 1, -int(j.get("score") or 0), int(j.get("age_days") if j.get("age_days") is not None else 99)))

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
        "screened_out": screened_out[:40],
        "ats_errors": ats_errors,
        "browser_fallback_targets": browser_targets,
    }

    text = json.dumps(output, indent=2, ensure_ascii=False)
    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
        direct_n = sum(1 for m in ats_matches if m.get("tier") == "direct")
        caveat_n = sum(1 for m in ats_matches if m.get("tier") != "direct")
        print(f"Scan complete: {direct_n} strong matches, {caveat_n} caveat matches, {len(aggregator_leads)} verified leads, {len(ats_audited_zero)} zero-match portals, {len(screened_out)} filtered out -> {out_path}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

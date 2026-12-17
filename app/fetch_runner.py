"""Runs a job search (the "Find jobs" dialog): calls each selected source for the person's search
terms and places, keeps the jobs that fit, saves them, and adds them to that person's job list,
while keeping progress the frontend can poll."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

import httpx

from .companies_seed import TierIndex, company_key
from .config import JSEARCH_MONTHLY_LIMIT, JSEARCH_USER_LIMIT, STALE_DAYS, USER_AGENT
from .db import get_conn, get_meta, now_iso, set_meta
from .fetchers import SOURCES
from .geo import COUNTRIES, remote_open_to
from .normalize import (classify_location, detect_skills, make_ids,
                        parse_date, parse_experience, parse_salary_text, seniority, strip_html, to_usd)
from .profiles import user_profiles
from .search import best_query, in_locations, parse_query

STATE = {"running": False, "started_at": None, "finished_at": None, "sources": {}, "by": None, "user_id": None,
         "summary": None, "found": 0, "new_for_you": 0}
_task = None


# ---------------------------------------------------------------- JSearch quota counters
def _month():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def _count(conn, key):
    u = get_meta(conn, key, {})
    return u.get("count", 0) if u.get("month") == _month() else 0


def jsearch_used(user_id=None) -> int:
    """Requests used this month: in total, or by one user."""
    with get_conn() as conn:
        return _count(conn, f"jsearch_usage:{user_id}" if user_id else "jsearch_usage")


def jsearch_remaining(user) -> int:
    total_left = JSEARCH_MONTHLY_LIMIT - jsearch_used()
    if user["is_admin"]:
        return max(total_left, 0)
    return max(min(total_left, JSEARCH_USER_LIMIT - jsearch_used(user["id"])), 0)


def jsearch_user_limit(user) -> int:
    return JSEARCH_MONTHLY_LIMIT if user["is_admin"] else JSEARCH_USER_LIMIT


def _jsearch_count(user_id):
    with get_conn() as conn:
        for key in ("jsearch_usage", f"jsearch_usage:{user_id}"):
            set_meta(conn, key, {"month": _month(), "count": _count(conn, key) + 1})


# ---------------------------------------------------------------- cleaning + saving
def _prepare(raw, tiers: TierIndex, ctx: dict):
    """Clean one raw job, and decide if it fits this search. Returns (job, query text) or None."""
    title = strip_html(raw.get("title") or "").strip()
    company = strip_html(raw.get("company") or "").strip() or "Unknown company"
    url = raw.get("url")
    if not title or not url:
        return None
    desc = strip_html(raw.get("description") or "")

    # what: one of the search terms (sources that searched for it are trusted on borderline titles)
    q = best_query(title, desc, ctx["queries"])
    if not q and raw.get("query"):
        q = next((x for x in ctx["queries"] if x["text"] == raw["query"]), None)
    if not q:
        return None

    # where
    loc = classify_location(raw.get("location") or "", title, raw.get("is_remote"), raw.get("workplace"), raw.get("region"))
    searched = raw.get("searched")  # the place a source was asked about ("python developer in Pune, India")
    if searched and not loc["country"] and loc["work_mode"] != "remote":
        loc["country"] = searched["country"]
    if loc["work_mode"] == "remote":
        if not ctx["remote"]:
            return None
        if ctx["home_country"] and remote_open_to(loc["region"], ctx["home_country"]) == 0:
            return None  # e.g. "US only" for someone in India
    else:
        if not ctx["onsite"]:
            return None
        trusted = searched and loc["country"] == searched["country"]
        if not trusted and not in_locations(loc["city"], raw.get("location") or "", loc["country"], ctx["locations"]):
            return None

    # when
    posted = parse_date(raw.get("posted_at"))
    if posted and posted < ctx["since"]:
        return None

    lo, hi = raw.get("salary_usd") or (None, None)
    if lo is None and raw.get("salary_raw"):
        lo, hi = to_usd(*raw["salary_raw"], guess=False)
    if lo is None and raw.get("salary_text"):
        lo, hi = parse_salary_text(raw["salary_text"])

    exp = raw.get("exp") or parse_experience(f"{title}\n{desc}")
    skills = detect_skills(f"{title}\n{desc}")
    row = tiers.lookup(company)
    ckey = row["key"] if row else company_key(company)
    jid, dedup = make_ids(raw["source"], raw.get("source_id") or url, title, ckey,
                          loc["city"] or loc["work_mode"])
    return {
        "id": jid, "dedup_key": dedup, "source": raw["source"], "publisher": raw.get("publisher"),
        "title": title, "company": company, "company_key": ckey,
        "location": (raw.get("location") or "").strip()[:300],
        **loc,
        "salary_min_usd": lo, "salary_max_usd": hi, "salary_text": raw.get("salary_text") or "",
        "exp_min": exp[0] if exp else None, "exp_max": exp[1] if exp else None,
        "seniority": seniority(title), "employment_type": raw.get("employment_type"),
        "posted_at": posted, "url": url,
        "snippet": desc[:400], "description": desc[:12000], "skills": json.dumps(skills),
        "alt_links": json.dumps(raw.get("alt_links") or []),
    }, q["text"]


_UPDATABLE = ["title", "company", "location", "city", "country", "region", "work_mode",
              "salary_min_usd", "salary_max_usd", "salary_text", "exp_min", "exp_max", "seniority",
              "employment_type", "posted_at", "url", "snippet", "description", "skills", "publisher"]


def _save_batch(conn, jobs, now):
    """Insert new jobs, refresh known ones, and merge duplicates (same job on another site)
    as "also listed on" links. Few round trips, so it's quick on a remote database too.
    Returns the id each job was saved under (a duplicate maps to the job it was merged into)."""
    by_id, by_dedup = {}, {}
    for r in conn.execute("SELECT id, dedup_key, url, alt_links FROM jobs").fetchall():
        r = {"id": r["id"], "dedup_key": r["dedup_key"], "url": r["url"], "alt_links": json.loads(r["alt_links"] or "[]")}
        by_id[r["id"]] = r
        by_dedup[r["dedup_key"]] = r
    inserts, updates, alt_changed, saved_as = [], [], {}, []
    for job in jobs:
        if job["id"] in by_id:
            updates.append([job[c] for c in _UPDATABLE] + [now, job["id"]])
            saved_as.append(job["id"])
            continue
        dup = by_dedup.get(job["dedup_key"])
        if dup:
            saved_as.append(dup["id"])
            links = dup["alt_links"]
            if job["url"] != dup["url"] and all(l["url"] != job["url"] for l in links) and len(links) < 6:
                links.append({"source": job["publisher"] or job["source"], "url": job["url"]})
            alt_changed[dup["id"]] = links
            continue
        inserts.append(job)
        saved_as.append(job["id"])
        rec = {"id": job["id"], "dedup_key": job["dedup_key"], "url": job["url"], "alt_links": json.loads(job["alt_links"])}
        by_id[job["id"]] = by_dedup[job["dedup_key"]] = rec
    if updates:
        sets = ", ".join(f"{c}=?" for c in _UPDATABLE)
        conn.executemany(f"UPDATE jobs SET {sets}, last_seen=? WHERE id=?", updates)
    if inserts:
        cols = list(inserts[0].keys()) + ["first_seen", "last_seen"]
        conn.executemany(f"INSERT INTO jobs({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})",
                         [list(j.values()) + [now, now] for j in inserts])
    if alt_changed:
        conn.executemany("UPDATE jobs SET alt_links=?, last_seen=? WHERE id=?",
                         [(json.dumps(l), now, i) for i, l in alt_changed.items()])
    return saved_as


def _add_to_user(conn, user_id, found: list[tuple[str, str]], now) -> int:
    """Put found jobs on the person's list. Returns how many weren't there before."""
    had = {r["job_id"] for r in conn.execute("SELECT job_id FROM user_jobs WHERE user_id=?", (user_id,))}
    rows = list({jid: (user_id, jid, q, 0, now) for jid, q in found}.values())
    conn.executemany("INSERT INTO user_jobs(user_id, job_id, query, hidden, found_at) VALUES(?,?,?,?,?) "
                     "ON CONFLICT(user_id, job_id) DO UPDATE SET query=excluded.query", rows)
    return sum(1 for r in rows if r[1] not in had)


# ---------------------------------------------------------------- run
async def _run_source(key, client, base_ctx, user_id):
    label, fn, _ = SOURCES[key]
    st = STATE["sources"][key]
    st["status"] = "running"
    ctx = dict(base_ctx)
    try:
        raw_jobs = await fn(client, ctx)
        now = now_iso()
        with get_conn() as conn:
            tiers = TierIndex(conn)
            kept = [x for x in (_prepare(raw, tiers, base_ctx) for raw in raw_jobs) if x]
            saved_as = _save_batch(conn, [job for job, _ in kept], now)
            new = _add_to_user(conn, user_id, [(jid, q) for jid, (_, q) in zip(saved_as, kept)], now)
        st.update(status="done", count=len(set(saved_as)), new=new, warnings=ctx.get("warnings") or [])
        STATE["found"] += len(set(saved_as))
        STATE["new_for_you"] += new
    except Exception as e:
        st.update(status="error", error=str(e) or type(e).__name__)


def search_context(search: dict, user) -> dict:
    """What the fetchers need to know about one search."""
    profiles = user_profiles(user["resume"])
    queries = []
    for key in search["resumes"]:
        if key in profiles and profiles[key]["query"]:
            p = profiles[key]
            queries.append({**parse_query(p["query"]), "key": key, "terms": p["remote_terms"][:2] or [p["query"]]})
    for text in search["queries"]:
        if text.lower() not in {q["text"].lower() for q in queries}:
            queries.append({**parse_query(text), "key": None, "terms": [text]})
    locations = [{"country": l["country"], "city": l.get("city", ""),
                  "country_name": COUNTRIES.get(l["country"], {}).get("name", "")} for l in search["locations"]]
    since = datetime.now(timezone.utc) - timedelta(days=search["days"] + 1)
    return {
        "queries": queries, "locations": locations,
        "remote": search["remote"], "onsite": search["onsite"] and bool(locations),
        "days": search["days"], "since": since.isoformat(timespec="seconds"),
        "home_country": user["settings"].get("country") or "",
    }


async def _run(sources, search, user):
    with get_conn() as conn:
        ats_companies = [(r["name"], r["ats"], r["ats_slug"]) for r in
                         conn.execute("SELECT name, ats, ats_slug FROM companies WHERE ats IS NOT NULL AND ats_slug IS NOT NULL")]
    base_ctx = {
        **search_context(search, user), "ats_companies": ats_companies,
        "jsearch_remaining": lambda: jsearch_remaining(user), "jsearch_count": lambda: _jsearch_count(user["id"]),
    }
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as client:
            await asyncio.gather(*(_run_source(k, client, base_ctx, user["id"]) for k in sources))
        with get_conn() as conn:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)).isoformat(timespec="seconds")
            conn.execute("DELETE FROM jobs WHERE last_seen < ? AND id NOT IN (SELECT job_id FROM applications)", (cutoff,))
            conn.execute("DELETE FROM user_jobs WHERE job_id NOT IN (SELECT id FROM jobs)")
            set_meta(conn, "last_fetch", now_iso())
            set_meta(conn, f"last_fetch:{user['id']}", now_iso())
    finally:
        STATE["running"] = False
        STATE["finished_at"] = now_iso()


def start_fetch(sources: list[str], search: dict, user) -> bool:
    global _task
    if STATE["running"]:
        return False
    what = [*search["queries"]]
    STATE.update(running=True, started_at=now_iso(), finished_at=None, sources={}, by=user["name"],
                 user_id=user["id"], found=0, new_for_you=0,
                 summary={"resumes": search["resumes"], "queries": what, "locations": search["locations"],
                          "remote": search["remote"], "onsite": search["onsite"], "days": search["days"]})
    run_keys = []
    for key in sources:
        if key not in SOURCES:
            continue
        label, _, configured = SOURCES[key]
        if configured and not configured():
            STATE["sources"][key] = {"label": label, "status": "skipped", "count": 0, "new": 0,
                                     "error": "No API key configured on the server"}
            continue
        STATE["sources"][key] = {"label": label, "status": "pending", "count": 0, "new": 0, "error": None}
        run_keys.append(key)
    _task = asyncio.create_task(_run(run_keys, search, user))
    return True

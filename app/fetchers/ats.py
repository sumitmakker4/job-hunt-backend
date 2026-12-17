"""Company career portals with public job feeds: Greenhouse, Lever, Ashby, Workday.

Companies (and their board slugs) come from the companies table, so any company
you add on the Companies page with an ATS + slug gets fetched too.
"""

import asyncio
import re

from ..geo import remote_open_to
from ..normalize import classify_location, parse_date
from ..search import in_locations, maybe_relevant

MAX_DETAILS_PER_COMPANY = 40


def _relevant(ctx, title, location, workplace=None, is_remote=None):
    """A job for one of the search terms, in a searched place (or remote and open to you).
    Checked on the title before fetching descriptions, so it's cheap."""
    if not maybe_relevant(title or "", ctx["queries"]):
        return False
    loc = classify_location(location, title, is_remote=is_remote, workplace=workplace)
    if loc["work_mode"] == "remote":
        return ctx["remote"] and (not ctx["home_country"] or remote_open_to(loc["region"], ctx["home_country"]) != 0)
    return ctx["onsite"] and in_locations(loc["city"], location, loc["country"], ctx["locations"])


async def _greenhouse(client, company, slug, ctx):
    r = await client.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    r.raise_for_status()
    picked = [j for j in r.json().get("jobs", []) if _relevant(ctx, j.get("title"), (j.get("location") or {}).get("name", ""))]
    out = []
    for j in picked[:MAX_DETAILS_PER_COMPANY]:
        desc = ""
        try:
            d = await client.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{j['id']}")
            if d.status_code == 200:
                desc = d.json().get("content", "")
        except Exception:  # description is optional
            pass
        out.append({
            "source": "company_portals", "source_id": f"gh-{slug}-{j['id']}", "title": j["title"],
            "company": company, "location": (j.get("location") or {}).get("name", ""),
            "posted_at": j.get("first_published") or j.get("updated_at"), "url": j.get("absolute_url"),
            "description": desc,
        })
    return out


async def _lever(client, company, slug, ctx):
    r = await client.get(f"https://api.lever.co/v0/postings/{slug}", params={"mode": "json"})
    r.raise_for_status()
    out = []
    for j in r.json():
        cats = j.get("categories") or {}
        loc = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        workplace = j.get("workplaceType")
        if not _relevant(ctx, j.get("text"), loc, workplace=workplace):
            continue
        sal = j.get("salaryRange") or {}
        out.append({
            "source": "company_portals", "source_id": f"lever-{slug}-{j['id']}", "title": j["text"],
            "company": company, "location": loc, "workplace": workplace,
            "posted_at": j.get("createdAt"), "url": j.get("hostedUrl"),
            "description": (j.get("descriptionPlain") or "") + "\n" + "\n".join(
                (lst.get("text", "") + " " + re.sub(r"<[^>]+>", " ", lst.get("content", ""))) for lst in j.get("lists") or []),
            "employment_type": cats.get("commitment"),
            "salary_raw": (sal.get("min"), sal.get("max"), sal.get("currency"), (sal.get("interval") or "").replace("per-", "")) if sal else None,
        })
    return out


async def _ashby(client, company, slug, ctx):
    r = await client.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", params={"includeCompensation": "true"})
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        locs = [j.get("location") or ""] + [(s.get("location") or "") for s in j.get("secondaryLocations") or []]
        loc = ", ".join(x for x in locs if x)
        if not _relevant(ctx, j.get("title"), loc, workplace=j.get("workplaceType"), is_remote=j.get("isRemote")):
            continue
        comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
        out.append({
            "source": "company_portals", "source_id": f"ashby-{slug}-{j.get('id')}", "title": j["title"],
            "company": company, "location": loc, "is_remote": j.get("isRemote"),
            "workplace": j.get("workplaceType"), "posted_at": j.get("publishedAt"),
            "url": j.get("jobUrl"), "description": j.get("descriptionPlain") or "",
            "employment_type": j.get("employmentType"), "salary_text": comp,
        })
    return out


async def _workday(client, company, slug, ctx):
    host, tenant, site = slug.split("|")
    base = f"https://{host}/wday/cxs/{tenant}/{site}"
    terms = list(dict.fromkeys(q["text"] for q in ctx["queries"]))[:3]
    postings = {}
    ok_responses = 0
    for term in terms:
        for offset in (0, 20):
            r = await client.post(f"{base}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": term})
            if r.status_code == 429:  # rate limit, or a bot-protection wall (we don't try to get around those)
                await asyncio.sleep(3)
                continue
            r.raise_for_status()
            ok_responses += 1
            batch = r.json().get("jobPostings") or []
            for jp in batch:
                postings.setdefault(jp.get("externalPath"), jp)
            if len(batch) < 20:
                break
            await asyncio.sleep(0.6)
    if not ok_responses:
        raise RuntimeError("portal blocks automated requests, use its careers page link")
    out = []
    for path, jp in list(postings.items()):
        if not path:
            continue
        # externalPath looks like /job/India---Bangalore/Title_JR123
        loc_hint = path.split("/")[2].replace("---", ", ").replace("-", " ") if path.count("/") >= 3 else ""
        loc = jp.get("locationsText") or ""
        if "location" in loc.lower():  # "4 Locations"
            loc = loc_hint
        if not _relevant(ctx, jp.get("title"), f"{loc}, {loc_hint}"):
            continue
        if len(out) >= MAX_DETAILS_PER_COMPANY:
            break
        desc, posted = "", None
        try:
            d = await client.get(f"{base}{path}")
            if d.status_code == 200:
                info = d.json().get("jobPostingInfo") or {}
                desc = info.get("jobDescription", "")
                posted = info.get("startDate")
                loc = info.get("location") or loc
                if info.get("additionalLocations"):
                    loc = ", ".join([loc, *info["additionalLocations"]])
            await asyncio.sleep(0.3)
        except Exception:
            pass
        out.append({
            "source": "company_portals", "source_id": f"wd-{tenant}-{path.rsplit('_', 1)[-1]}",
            "title": jp.get("title"), "company": company, "location": loc,
            "posted_at": posted or _workday_posted(jp.get("postedOn")),
            "url": f"https://{host}/en-US/{site}{path}", "description": desc,
        })
    return out


def _workday_posted(text):
    """'Posted 3 Days Ago' -> ISO date."""
    from datetime import datetime, timedelta, timezone

    if not text:
        return None
    t = text.lower()
    now = datetime.now(timezone.utc)
    if "today" in t:
        return parse_date(now.isoformat())
    if "yesterday" in t:
        return parse_date((now - timedelta(days=1)).isoformat())
    m = re.search(r"(\d+)\+?\s*day", t)
    if m:
        return parse_date((now - timedelta(days=int(m.group(1)))).isoformat())
    return None


HANDLERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "workday": _workday}


async def fetch_company_portals(client, ctx):
    companies = ctx["ats_companies"]  # list of (name, ats, slug)
    sem = asyncio.Semaphore(4)
    wd_lock = asyncio.Lock()  # Workday rate-limits hard: one tenant at a time
    errors = []

    async def run(name, ats, slug):
        handler = HANDLERS.get(ats)
        if not handler:
            return []
        try:
            async with sem:
                if ats == "workday":
                    async with wd_lock:
                        return await handler(client, name, slug, ctx)
                return await handler(client, name, slug, ctx)
        except Exception as e:  # one broken board shouldn't stop the rest
            errors.append(f"{name}: {e}" if isinstance(e, RuntimeError) else f"{name}: {type(e).__name__}")
            return []

    results = await asyncio.gather(*(run(*c) for c in companies))
    ctx["warnings"] = errors
    return [j for batch in results for j in batch]

"""Free job boards, no API key needed (mostly remote jobs). Boards with a search are asked for each
search term; full feeds are filtered by the search afterwards."""

import asyncio

from ..normalize import fix_mojibake, parse_salary_text, to_usd


async def _get_json(client, url, **kw):
    r = await client.get(url, **kw)
    r.raise_for_status()
    return r.json()


def _terms(ctx, per_query):
    return list(dict.fromkeys(t for q in ctx["queries"] for t in q["terms"][:per_query]))


async def fetch_remotive(client, ctx):
    # Remotive asks for few calls per day; one search per term is fine for manual fetching.
    if not ctx["remote"]:
        return []
    jobs, seen = [], set()
    for term in _terms(ctx, 2):
        data = await _get_json(client, "https://remotive.com/api/remote-jobs", params={"search": term, "limit": 100})
        for j in data.get("jobs", []):
            if j["id"] in seen:
                continue
            seen.add(j["id"])
            jobs.append({
                "source": "remotive", "source_id": str(j["id"]), "title": j.get("title", ""),
                "company": (j.get("company_name") or "").strip(), "location": "Remote",
                "region": j.get("candidate_required_location") or "", "is_remote": True,
                "salary_text": j.get("salary") or "", "salary_usd": parse_salary_text(j.get("salary")),
                "posted_at": j.get("publication_date"), "url": j.get("url"),
                "description": j.get("description"), "employment_type": j.get("job_type"),
            })
    return jobs


async def fetch_remoteok(client, ctx):
    if not ctx["remote"]:
        return []
    data = await _get_json(client, "https://remoteok.com/api")
    jobs = []
    for j in data[1:]:  # first item is a legal notice
        if not isinstance(j, dict) or not j.get("position"):
            continue
        lo, hi = j.get("salary_min") or 0, j.get("salary_max") or 0
        jobs.append({
            "source": "remoteok", "source_id": str(j.get("id")), "title": fix_mojibake(j["position"]),
            "company": fix_mojibake(j.get("company") or ""), "location": "Remote",
            "region": j.get("location") or "", "is_remote": True,
            "salary_text": f"${int(lo):,}–${int(hi):,}" if lo or hi else "",
            "salary_usd": to_usd(lo, hi, "USD", "year"),
            "posted_at": j.get("date"), "url": j.get("url"),
            "description": fix_mojibake(j.get("description") or "") + " " + " ".join(j.get("tags") or []),
        })
    return jobs


async def fetch_himalayas(client, ctx):
    if not ctx["remote"]:
        return []
    jobs, seen = [], set()
    for term in _terms(ctx, 2):
        for page in (1, 2):
            data = await _get_json(client, "https://himalayas.app/jobs/api/search", params={"q": term, "page": page})
            batch = data.get("jobs", [])
            for j in batch:
                guid = j.get("guid") or j.get("applicationLink")
                if guid in seen:
                    continue
                seen.add(guid)
                restrictions = j.get("locationRestrictions") or []
                region = ", ".join(r if isinstance(r, str) else str(r.get("name", "")) for r in restrictions) or "Worldwide"
                period = {"hourly": "hour", "monthly": "month", "annual": "year", "yearly": "year"}.get(
                    (j.get("salaryPeriod") or "annual").lower(), "year")
                cur = j.get("currency") or "USD"
                lo, hi = j.get("minSalary"), j.get("maxSalary")
                jobs.append({
                    "source": "himalayas", "source_id": guid, "title": j.get("title", ""),
                    "company": j.get("companyName") or "", "location": "Remote", "region": region,
                    "is_remote": True,
                    "salary_text": f"{cur} {lo or ''}–{hi or ''}/{period}" if (lo or hi) else "",
                    "salary_usd": to_usd(lo, hi, cur, period, guess=False),
                    "posted_at": j.get("pubDate"), "url": j.get("applicationLink") or guid,
                    "description": j.get("description") or j.get("excerpt"),
                    "employment_type": j.get("employmentType"),
                })
            if len(batch) < 20:
                break
            await asyncio.sleep(0.5)
    return jobs


async def fetch_arbeitnow(client, ctx):
    if not ctx["remote"] and not any(l["country"] == "DE" for l in ctx["locations"]):
        return []  # its on-site jobs are all in Germany
    jobs = []
    for page in (1, 2, 3):
        data = await _get_json(client, "https://www.arbeitnow.com/api/job-board-api", params={"page": page})
        for j in data.get("data", []):
            # on-site jobs (mostly Germany) are kept only for people searching in that country
            remote = bool(j.get("remote"))
            jobs.append({
                "source": "arbeitnow", "source_id": j.get("slug"), "title": j.get("title", ""),
                "company": j.get("company_name") or "",
                "location": "Remote" if remote else f"{j.get('location') or ''}, Germany",
                "region": (j.get("location") or "") if remote else None, "is_remote": remote,
                "posted_at": j.get("created_at"), "url": j.get("url"),
                "description": (j.get("description") or "") + " " + " ".join(j.get("tags") or []),
                "employment_type": ", ".join(j.get("job_types") or []),
            })
        if not data.get("links", {}).get("next"):
            break
    return jobs

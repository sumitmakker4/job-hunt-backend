"""JSearch on RapidAPI (API v5, endpoint /search-v2): listings from LinkedIn, Indeed,
Glassdoor, Naukri, Shine and more.

Free plan is about 200 requests/month. A search uses, for each search term: one request per
place (JSEARCH_LOCAL_PAGES when there's only one place) + 1 request for remote jobs.
"""

from ..config import JSEARCH_LOCAL_PAGES, RAPIDAPI_KEY
from ..geo import COUNTRIES
from ..normalize import to_usd

HOST = "jsearch.p.rapidapi.com"


def configured():
    return bool(RAPIDAPI_KEY)


def _pages(n_places: int) -> int:
    return JSEARCH_LOCAL_PAGES if n_places == 1 else 1


def requests_needed(n_queries: int, n_places: int, remote: bool, onsite: bool) -> int:
    per_query = (n_places * _pages(n_places) if onsite else 0) + (1 if remote else 0)
    return n_queries * per_query


_DATE_POSTED = {1: "today", 3: "3days", 7: "week"}  # anything longer: "month"


async def _search(client, ctx, params):
    """One request. Returns (jobs, cursor for the next page)."""
    if ctx["jsearch_remaining"]() <= 0:
        raise RuntimeError("Your JSearch requests for this month are used up. They reset on the 1st.")
    r = await client.get(f"https://{HOST}/search-v2", params=params,
                         headers={"X-RapidAPI-Key": RAPIDAPI_KEY, "X-RapidAPI-Host": HOST})
    ctx["jsearch_count"]()
    if r.status_code in (401, 403):
        raise RuntimeError("JSearch rejected the API key (check RAPIDAPI_KEY and the JSearch subscription)")
    if r.status_code == 429:
        raise RuntimeError("JSearch quota/rate limit hit (429)")
    r.raise_for_status()
    data = r.json().get("data") or {}
    if isinstance(data, list):  # older API versions
        return data, None
    return data.get("jobs") or [], data.get("cursor")


def _convert(j):
    period = {"YEAR": "year", "MONTH": "month", "HOUR": "hour", "WEEK": "week", "DAY": "day"}.get(
        (j.get("job_salary_period") or "YEAR").upper(), "year")
    country = (j.get("job_country") or "").upper()
    cur = j.get("job_salary_currency") or COUNTRIES.get(country, {}).get("currency", "USD")
    lo, hi = j.get("job_min_salary"), j.get("job_max_salary")
    exp_months = (j.get("job_required_experience") or {}).get("required_experience_in_months")
    loc = ", ".join(x for x in (j.get("job_city"), j.get("job_state"), j.get("job_country")) if x)
    return {
        "source": "jsearch", "source_id": j.get("job_id"), "title": j.get("job_title", ""),
        "company": j.get("employer_name") or "", "location": loc or j.get("job_location") or "",
        "is_remote": bool(j.get("job_is_remote")),
        "region": loc if j.get("job_is_remote") else None,
        "salary_usd": to_usd(lo, hi, cur, period, guess=False),
        "salary_text": j.get("job_salary_string") or (f"{cur} {lo or ''}–{hi or ''}/{period}" if (lo or hi) else ""),
        "posted_at": j.get("job_posted_at_datetime_utc") or j.get("job_posted_at_timestamp"),
        "url": j.get("job_apply_link") or j.get("job_google_link"),
        "description": j.get("job_description"), "employment_type": j.get("job_employment_type"),
        "exp": (exp_months / 12, None) if exp_months else None,
        "publisher": j.get("job_publisher"),
        # other places to apply for the same job (LinkedIn, Naukri, company site, ...)
        "alt_links": [{"source": o.get("publisher") or "Apply", "url": o["apply_link"]}
                      for o in (j.get("apply_options") or [])
                      if o.get("apply_link") and o.get("apply_link") != j.get("job_apply_link")][:6],
    }


async def fetch(client, ctx):
    jobs = []
    date_posted = _DATE_POSTED.get(ctx["days"], "month")
    places = ctx["locations"] if ctx["onsite"] else []
    for q in ctx["queries"]:
        for loc in places:
            place = ", ".join(x for x in (loc["city"].replace(" NCR", ""), loc["country_name"]) if x)
            cursor = None
            for _ in range(_pages(len(places))):
                params = {"query": f"{q['text']} in {place}", "date_posted": date_posted,
                          "country": loc["country"].lower()}
                if cursor:
                    params["cursor"] = cursor
                data, cursor = await _search(client, ctx, params)
                jobs += [{**_convert(j), "query": q["text"], "searched": loc} for j in data]
                if not cursor or len(data) < 10:
                    break
        if ctx["remote"]:
            params = {"query": f"{q['text']} remote", "work_from_home": "true", "date_posted": date_posted}
            if ctx["home_country"]:
                params["country"] = ctx["home_country"].lower()
            data, _ = await _search(client, ctx, params)
            jobs += [{**_convert(j), "query": q["text"]} for j in data]
    return jobs

"""Each fetcher is an async function fetch(client, ctx) -> list[raw job dict].

Raw job keys: source, source_id, title, company, location, url, description,
and optionally: is_remote, workplace, region, salary_usd (lo, hi per year), salary_text,
posted_at, employment_type, exp (lo, hi), local (True if searched for in the user's city).
"""

from . import adzuna, ats, free_remote, jsearch

# key -> (label, fetch function, needs_key_check)
SOURCES = {
    "remotive": ("Remotive (remote)", free_remote.fetch_remotive, None),
    "remoteok": ("RemoteOK (remote)", free_remote.fetch_remoteok, None),
    "himalayas": ("Himalayas (remote)", free_remote.fetch_himalayas, None),
    "arbeitnow": ("Arbeitnow (remote + Germany)", free_remote.fetch_arbeitnow, None),
    "company_portals": ("Company career portals", ats.fetch_company_portals, None),
    "adzuna": ("Adzuna (19 countries)", adzuna.fetch, adzuna.configured),
    "jsearch": ("JSearch (LinkedIn/Indeed/Glassdoor)", jsearch.fetch, jsearch.configured),
}

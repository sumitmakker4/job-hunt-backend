"""Adzuna: job search in 19 countries. Free key: https://developer.adzuna.com"""

from ..config import ADZUNA_APP_ID, ADZUNA_APP_KEY
from ..geo import COUNTRIES
from ..normalize import to_usd

# countries Adzuna has a site for (our code -> theirs)
SUPPORTED = {"GB": "gb", "US": "us", "AT": "at", "AU": "au", "BE": "be", "BR": "br", "CA": "ca", "CH": "ch",
             "DE": "de", "ES": "es", "FR": "fr", "IN": "in", "IT": "it", "MX": "mx", "NL": "nl", "NZ": "nz",
             "PL": "pl", "SG": "sg", "ZA": "za"}


def configured():
    return bool(ADZUNA_APP_ID and ADZUNA_APP_KEY)


async def fetch(client, ctx):
    places = [l for l in ctx["locations"] if l["country"] in SUPPORTED] if ctx["onsite"] else []
    if ctx["onsite"] and not places:
        raise RuntimeError("Adzuna doesn't cover the countries you picked")
    skipped = [l["country_name"] or l["country"] for l in ctx["locations"] if l["country"] not in SUPPORTED]
    if skipped:
        ctx["warnings"] = [f"Adzuna doesn't cover {', '.join(dict.fromkeys(skipped))}"]
    jobs, seen = [], set()
    pages = (1, 2) if len(places) == 1 else (1,)
    for q in ctx["queries"]:
        for loc in places:
            site, currency = SUPPORTED[loc["country"]], COUNTRIES[loc["country"]]["currency"]
            params = {
                "app_id": ADZUNA_APP_ID, "app_key": ADZUNA_APP_KEY, "what": q["text"],
                "results_per_page": 50, "max_days_old": ctx["days"], "sort_by": "date",
                "content-type": "application/json",
            }
            if loc["city"]:
                params["where"] = loc["city"].replace(" NCR", "")
            for page in pages:
                r = await client.get(f"https://api.adzuna.com/v1/api/jobs/{site}/search/{page}", params=params)
                if r.status_code in (401, 403):
                    raise RuntimeError("Adzuna rejected the API key, check ADZUNA_APP_ID / ADZUNA_APP_KEY")
                r.raise_for_status()
                results = r.json().get("results", [])
                for j in results:
                    if j["id"] in seen:
                        continue
                    seen.add(j["id"])
                    lo, hi = j.get("salary_min"), j.get("salary_max")
                    predicted = str(j.get("salary_is_predicted")) == "1"  # Adzuna's own estimate: not shown
                    area = (j.get("location") or {}).get("area") or []
                    jobs.append({
                        "source": "adzuna", "source_id": str(j["id"]), "title": j.get("title", ""),
                        "company": (j.get("company") or {}).get("display_name", ""),
                        "location": ", ".join(reversed(area)) or (j.get("location") or {}).get("display_name", ""),
                        "salary_usd": (None, None) if predicted else to_usd(lo, hi, currency, "year"),
                        "salary_text": "" if predicted or not (lo or hi) else f"{currency} {int(lo or 0):,}–{int(hi or 0):,}",
                        "posted_at": j.get("created"), "url": j.get("redirect_url"),
                        "description": j.get("description"), "employment_type": j.get("contract_time"),
                        "query": q["text"], "searched": loc,
                    })
                if len(results) < 50:
                    break
    return jobs

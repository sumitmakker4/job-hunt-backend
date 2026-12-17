"""Ready-made search links for job portals we don't scrape (LinkedIn, Indeed, Naukri, ...).
Clicking one opens the portal's own search with your role and place already filled in."""

import re
from urllib.parse import quote, quote_plus, urlencode

from .geo import COUNTRIES

# Indeed has a site per country
_INDEED = {"US": "www", "GB": "uk", "IN": "in", "CA": "ca", "AU": "au", "DE": "de", "FR": "fr", "NL": "nl",
           "IE": "ie", "ES": "es", "IT": "it", "SG": "sg", "AE": "ae", "BR": "br", "MX": "mx", "JP": "jp",
           "PH": "ph", "MY": "malaysia", "PK": "pk", "ZA": "za", "NZ": "nz", "PL": "pl", "CH": "ch", "AT": "at",
           "BE": "be", "SE": "se", "PT": "pt", "AR": "ar", "CO": "co", "CL": "cl", "NG": "ng", "SA": "sa"}


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


def linkedin(keywords, location="Worldwide", mode=None, past_days=None):
    params = {"keywords": keywords, "location": location or "Worldwide"}
    if mode:
        params["f_WT"] = {"onsite": "1", "remote": "2", "hybrid": "3"}[mode]
    if past_days:
        params["f_TPR"] = f"r{past_days * 86400}"
    return "https://www.linkedin.com/jobs/search/?" + urlencode(params)


def indeed(keywords, country, location=""):
    sub = _INDEED.get(country)
    if not sub:
        return None
    return f"https://{sub}.indeed.com/jobs?" + urlencode({"q": keywords, "l": location, "fromage": 14})


def naukri(keywords, location=None, experience=None):
    path = f"{_slug(keywords)}-jobs" + (f"-in-{_slug(location)}" if location else "")
    params = {"k": keywords}
    if location:
        params["l"] = location
    if experience is not None:
        params["experience"] = experience
    return f"https://www.naukri.com/{path}?" + urlencode(params)


def google_jobs(keywords):
    return f"https://www.google.com/search?q={quote_plus(keywords)}&ibp=htl;jobs"


def glassdoor(keywords):
    return "https://www.glassdoor.com/Job/jobs.htm?" + urlencode({"sc.keyword": keywords})


def _place(city, country):
    name = COUNTRIES.get(country, {}).get("name", "")
    return ", ".join(x for x in (city, name) if x)


def for_job(job) -> dict:
    """Links to find this same job on other portals."""
    kw = f"{job['title']} {job['company']}"
    country = job.get("country")
    out = {"LinkedIn": linkedin(kw, COUNTRIES.get(country, {}).get("name") if job.get("work_mode") != "remote" else None),
           "Google": google_jobs(kw)}
    if country == "IN":
        out["Naukri"] = naukri(kw)
    return out


def for_company(name: str, country: str = "", role_keywords: str = "developer") -> dict:
    out = {"LinkedIn": linkedin(f"{name} {role_keywords}", COUNTRIES.get(country, {}).get("name")),
           "Google": f"https://www.google.com/search?q={quote(name + ' careers')}"}
    if country == "IN":
        out["Naukri"] = naukri(f"{name} {role_keywords}")
    return out


def portal_searches(query: str, country: str = "", city: str = "", years: int = 3, remote_only=False) -> list[dict]:
    """Quick searches for the Portal search page, for one resume's target role."""
    q = query
    place = _place(city, country)
    out = []
    if place and not remote_only:
        out.append({"portal": "LinkedIn", "label": f"{place} · past week", "url": linkedin(q, place, None, 7)})
    if country and not remote_only:
        name = COUNTRIES[country]["name"]
        out.append({"portal": "LinkedIn", "label": f"Remote in {name} · past week", "url": linkedin(q, name, "remote", 7)})
    out.append({"portal": "LinkedIn", "label": "Remote · worldwide", "url": linkedin(q, "Worldwide", "remote", 7)})
    if indeed(q, country) and not remote_only:
        out.append({"portal": "Indeed", "label": place or COUNTRIES[country]["name"], "url": indeed(q, country, city)})
    out.append({"portal": "Indeed", "label": "Remote", "url": indeed(q, country or "US", "remote")})
    out.append({"portal": "Glassdoor", "label": "All locations", "url": glassdoor(q)})
    out.append({"portal": "Google Jobs", "label": place or "Anywhere",
                "url": google_jobs(f"{q} jobs {place}" if place and not remote_only else f"remote {q} jobs")})
    if country == "IN":
        out += [
            {"portal": "Naukri", "label": city or "India", "url": naukri(q, city.replace(" NCR", "") if city else None, years)},
            {"portal": "Foundit", "label": city or "India",
             "url": "https://www.foundit.in/srp/results?" + urlencode({"query": q, "locations": city or "India"})},
            {"portal": "Instahyre", "label": "Product companies", "url": "https://www.instahyre.com/"},
            {"portal": "Cutshort", "label": "Startups", "url": "https://cutshort.io/jobs"},
        ]
    if country == "GB":
        out.append({"portal": "Reed", "label": city or "UK", "url": f"https://www.reed.co.uk/jobs/{_slug(q)}-jobs" + (f"-in-{_slug(city)}" if city else "")})
    if country in ("AU", "NZ"):
        out.append({"portal": "Seek", "label": city or COUNTRIES[country]["name"],
                    "url": f"https://www.seek.com.{'au' if country == 'AU' else 'co.nz'}/{_slug(q)}-jobs"})
    if country in ("DE", "AT", "CH"):
        out.append({"portal": "StepStone", "label": city or COUNTRIES[country]["name"],
                    "url": f"https://www.stepstone.de/jobs/{_slug(q)}" + (f"/in-{_slug(city)}" if city else "")})
    out += [
        {"portal": "Wellfound", "label": "Startups", "url": "https://wellfound.com/jobs"},
        {"portal": "We Work Remotely", "label": "Remote", "url": "https://weworkremotely.com/remote-jobs/search?" + urlencode({"term": q})},
    ]
    return out

"""What a search is for, and whether a job fits it. Works for any kind of job:
"Python developer", "Product manager", "Staff nurse", "Data analyst", ...

A query has a *subject* (python, product, data) and a *role* (developer, manager, analyst).
Sources that were searched with the query are trusted; full feeds (company career sites,
some job boards) are filtered with `matches`.
"""

import re

# words that say how senior, not what the job is
_FILLER = {"senior", "junior", "sr", "jr", "lead", "staff", "principal", "head", "chief", "associate", "assistant",
           "intern", "trainee", "graduate", "entry", "level", "mid", "i", "ii", "iii", "iv", "and", "or", "the", "of",
           "with", "in", "for", "a", "an", "to", "at", "remote", "hybrid", "onsite", "full", "time", "part",
           "contract", "freelance", "role", "job", "jobs", "position", "experienced", "expert", "&", "/", "-"}

# role nouns; words in one group mean the same kind of job
ROLE_GROUPS = [
    {"developer", "engineer", "programmer", "sde", "swe", "coder", "development", "engineering"},
    {"manager", "management"},
    {"designer", "design"},
    {"analyst"},
    {"scientist", "researcher", "research"},
    {"consultant", "advisor", "adviser"},
    {"architect"},
    {"administrator", "admin"},
    {"accountant", "accounting", "bookkeeper"},
    {"nurse", "nursing"},
    {"teacher", "tutor", "instructor", "educator", "lecturer", "professor"},
    {"writer", "editor", "copywriter", "content"},
    {"recruiter", "recruiting", "talent"},
    {"marketer", "marketing"},
    {"sales", "seller", "salesperson"},
    {"specialist", "expert"},
    {"coordinator", "organizer"},
    {"executive"},
    {"officer"},
    {"representative", "agent", "associate"},
    {"technician", "mechanic"},
    {"support", "helpdesk", "service"},
    {"director"},
    {"lawyer", "attorney", "counsel", "paralegal", "legal"},
    {"doctor", "physician", "surgeon"},
    {"pharmacist"},
    {"chef", "cook"},
    {"driver"},
    {"operator"},
]
_ROLE_OF = {w: i for i, g in enumerate(ROLE_GROUPS) for w in g}
_WORD = re.compile(r"[a-z0-9][a-z0-9.+#]*")


def _words(text: str) -> list[str]:
    return [w.rstrip(".") for w in _WORD.findall((text or "").lower())]


def parse_query(text: str) -> dict:
    """'Senior Python Backend / Full-Stack Developer' -> subject python backend stack, role developer"""
    words = _words(text)
    roles = {_ROLE_OF[w] for w in words if w in _ROLE_OF}
    subject = [w for w in words if w not in _FILLER and w not in _ROLE_OF and len(w) > 1]
    if not subject and not roles:  # e.g. "software"
        subject = [w for w in words if w not in _FILLER][:2]
    return {"text": (text or "").strip(), "subject": subject, "roles": roles}


def _has(word: str, text: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text) is not None


def title_fit(title: str, q: dict) -> int:
    """2 = the title names the job ("Senior Python Developer" for "Python developer"),
    1 = the title is close and the description has to confirm it ("Backend Engineer" for
    "Python Backend Developer"), 0 = a different job."""
    t = (title or "").lower()
    if q["roles"] and not q["roles"] & {_ROLE_OF[w] for w in _words(t) if w in _ROLE_OF}:
        return 0  # a different kind of role: "Tax Manager" is not a "Product designer"
    if not q["subject"]:
        return 2 if q["roles"] else 0  # "Nurse": any nurse job
    if _has(q["subject"][0], t):
        return 2
    if any(_has(w, t) for w in q["subject"][1:3]):
        return 1
    return 0


def matches(title: str, description: str, q: dict) -> bool:
    fit = title_fit(title, q)
    if fit == 1:
        return _has(q["subject"][0], f"{title}\n{description}".lower())
    return fit == 2


def best_query(title: str, description: str, queries: list[dict]) -> dict | None:
    """The first query this job fits (strongest title fit first), or None."""
    scored = [(title_fit(title, q), i, q) for i, q in enumerate(queries)]
    for fit, _, q in sorted(scored, key=lambda x: (-x[0], x[1])):
        if fit and matches(title, description, q):
            return q
    return None


def maybe_relevant(title: str, queries: list[dict]) -> bool:
    """Cheap title-only check before fetching a job's full description."""
    return any(title_fit(title, q) for q in queries)


# ---------------------------------------------------------------- where
def place_name(loc: dict) -> str:
    from .geo import COUNTRIES
    return ", ".join(x for x in (loc.get("city"), COUNTRIES.get(loc.get("country"), {}).get("name")) if x)


def in_locations(job_city, job_location: str, job_country, locations: list[dict]) -> bool:
    """Is an on-site/hybrid job in one of the places being searched? A city means its whole metro
    area; a location without a city means anywhere in that country."""
    from .geo import is_near
    for loc in locations:
        if job_country != loc["country"]:
            continue
        if not loc.get("city") or is_near(job_city, job_location or "", loc["city"]):
            return True
    return False

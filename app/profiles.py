"""Search profiles: one per resume a user uploads (up to 2).

Each resume has a target role ("Python developer", "Frontend engineer"). The role and
the skills on that resume decide what the job sources are searched for and how
well each job matches.
"""

import re

from .normalize import SKILL_PATTERNS, STACKS, detect_skills
from .search import ROLE_GROUPS, parse_query

MAX_RESUMES = 2
_ROLE_WORDS = {w for g in ROLE_GROUPS for w in g}
def guess_role(variant: dict) -> str:
    """A starting target role from the resume itself: its headline, else the latest job title."""
    summary = variant.get("summary", "")
    first = re.split(r"\bwith\b|,|\.(?!js)", summary, maxsplit=1)[0].strip()
    if 3 <= len(first) <= 60 and parse_query(first)["roles"]:
        return first
    for e in variant.get("experience", []):
        if e.get("title", "").strip():
            return e["title"].strip()
    skills = [s for _, items in variant.get("skills", []) for s in items]
    found = [k for k in detect_skills(", ".join(skills[:8])) if k in STACKS]
    return f"{found[0]} developer" if found else ""


def resume_label(key: str, variant: dict) -> str:
    if variant.get("label"):
        return variant["label"]
    if key in ("node", "python"):  # resumes saved before labels existed
        return {"node": "Node.js", "python": "Python"}[key]
    role = variant.get("role") or guess_role(variant)
    named = detect_skills(role)  # "Senior Python Backend Developer" -> Python
    if named:
        return named[0]
    if len(role) <= 24:
        return " ".join(w if w[:1].isupper() else w.capitalize() for w in role.split())
    q = parse_query(role)
    words = q["subject"][:2] or [w for w in re.findall(r"[a-z]+", role.lower()) if w in _ROLE_WORDS][:1]
    return " ".join(w.capitalize() for w in words) or "General"


def resume_role(key: str, variant: dict) -> str:
    if variant.get("role"):
        return variant["role"]
    if key in ("node", "python"):
        return {"node": "Node.js developer", "python": "Python developer"}[key]
    return guess_role(variant)


def build_profile(key: str, variant: dict) -> dict:
    """Everything the fetchers and the match score need for one resume."""
    role = resume_role(key, variant)
    text = "\n".join([variant.get("summary", ""), *[f"{c}: {', '.join(i)}" for c, i in variant.get("skills", [])]])
    for p in variant.get("projects", []):
        text += "\n" + p.get("stack", "")
    skills = detect_skills(text)
    # the skills the role names, then the first ones listed on the resume
    first_listed = detect_skills(", ".join(i for _, items in variant.get("skills", [])[:1] for i in items))
    primary = list(dict.fromkeys([*detect_skills(role), *first_listed[:4]])) or skills[:4]
    q = parse_query(role)
    core = q["subject"]
    hints = [re.escape(w) for w in core[:2]] + [SKILL_PATTERNS[s] for s in primary if s in SKILL_PATTERNS]
    hints += ["|".join(sorted(ROLE_GROUPS[g])) for g in q["roles"]]
    terms = list(dict.fromkeys([" ".join(core[:2]) or role.lower(), *[s.lower().replace(".js", "") for s in primary[:3]]]))
    return {
        "key": key,
        "label": resume_label(key, variant),
        "query": role or "jobs",
        "remote_terms": [t for t in terms if t][:4],
        "primary_skills": primary,
        "skills": set(skills) | set(primary),
        "title_hints": hints,
    }


DEFAULT_PROFILE = {
    "key": "default", "label": "Any job", "query": "",
    "remote_terms": [], "primary_skills": [], "skills": set(),
    "title_hints": [],
}


def user_profiles(resume: dict) -> dict:
    """key -> profile for each of the user's resumes (a generic one if they have none yet)."""
    variants = (resume or {}).get("variants", {}) or {}
    out = {k: build_profile(k, v) for k, v in list(variants.items())[:MAX_RESUMES]}
    return out or {"default": dict(DEFAULT_PROFILE)}

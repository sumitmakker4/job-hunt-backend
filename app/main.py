import asyncio
import json
import re
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field, StringConstraints, field_validator

from . import fetch_runner, geo, links, users
from .companies_seed import company_key
from .config import COOKIE_SECURE, JSEARCH_LOCAL_PAGES, SESSION_DAYS
from .db import get_conn, get_meta, init_db, now_iso
from .fetchers import SOURCES, jsearch
from .normalize import SKILL_PATTERNS, detect_skills, match_score
from .profiles import MAX_RESUMES, guess_role, resume_label, resume_role
from .profiles import user_profiles as resume_profiles
from .resume_parse import parse_resume_pdf
from .search import in_locations
from .search import place_name as search_place_name
from .resume_pdf import build_resume_pdf, job_major_skills, resume_filename, resume_has
from .users import admin_user, current_user

Tier = Literal["top", "mid", "startup", "unknown"]
Status = Literal["saved", "applied", "interview", "offer", "rejected"]
# a resume's id: "r1"/"r2" for new ones (older ones may be "node"/"python")
ResumeKey = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,20}$")]


@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="Job Hunt", lifespan=lifespan)


# ================================================================ auth
class LoginIn(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


def _set_session_cookie(response: Response, token: str):
    response.set_cookie(users.COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=COOKIE_SECURE, path="/")


@app.post("/api/auth/login")
async def login(body: LoginIn, response: Response):
    with get_conn() as conn:
        user = users.authenticate(conn, body.email, body.password)
        if not user:
            await asyncio.sleep(0.7)  # slow down password guessing
            raise HTTPException(401, "Wrong email or password")
        token = users.create_session(conn, user["id"])
    _set_session_cookie(response, token)
    return {"ok": True}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(users.COOKIE)
    if token:
        with get_conn() as conn:
            users.delete_session(conn, token)
    response.delete_cookie(users.COOKIE, path="/")
    return {"ok": True}


# ================================================================ me / settings
DAY_CHOICES = (1, 3, 7, 14, 30)


def default_search(user) -> dict:
    """The person's last search, or a starting one from their resumes and home location."""
    s = user["settings"]
    saved = s.get("search")
    variants = list(user["resume"].get("variants", {}).keys())
    if saved:
        saved = {**saved, "resumes": [k for k in saved.get("resumes", []) if k in variants]}
        return saved
    home = [{"country": s["country"], "city": s.get("city", "")}] if s.get("country") else []
    return {"resumes": variants, "queries": [], "locations": home, "remote": True, "onsite": bool(home),
            "days": 14, "sources": [k for k, (_, _, cfg) in SOURCES.items() if not cfg or cfg()]}


def _places(user) -> list[dict]:
    """Where on-site jobs count as near: the places in the person's search (or their home)."""
    locs = default_search(user)["locations"]
    return locs or ([{"country": user["settings"]["country"], "city": user["settings"].get("city", "")}]
                    if user["settings"].get("country") else [])


def _me_out(user):
    with get_conn() as conn:
        files = users.list_files(conn, user["id"])
    variants = user["resume"].get("variants", {})
    s = user["settings"]
    return {
        "id": user["id"], "email": user["email"], "name": user["name"], "is_admin": bool(user["is_admin"]),
        "settings": s, "profiles": users.user_profiles(user), "resume_variants": list(variants.keys()),
        "resumes": [{"key": k, "label": resume_label(k, v), "role": resume_role(k, v)} for k, v in variants.items()],
        "max_resumes": MAX_RESUMES,
        "resume_ready": bool(variants and user["resume"].get("header", {}).get("name")),
        "location_ready": users.location_ready(user),
        "search": default_search(user),
        "country_name": geo.COUNTRIES.get(s.get("country"), {}).get("name", ""),
        "currency": geo.currency_info(geo.COUNTRIES.get(s.get("country"), {}).get("currency", "USD")),
        "files": files,
    }


@app.get("/api/me")
def me(user=Depends(current_user)):
    return _me_out(user)


class SettingsIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    experience_years: float = Field(ge=0, le=40)
    country: str = Field(default="", max_length=2)
    city: str = Field(default="", max_length=80)

    @field_validator("country")
    @classmethod
    def _known_country(cls, v):
        v = v.upper()
        if v and v not in geo.COUNTRIES:
            raise ValueError("Unknown country")
        return v


@app.put("/api/me/settings")
def update_settings(body: SettingsIn, user=Depends(current_user)):
    settings = {**user["settings"], "experience_years": body.experience_years, "country": body.country,
                "city": body.city.strip()}
    with get_conn() as conn:
        users.save_settings(conn, user["id"], settings)
        conn.execute("UPDATE users SET name=? WHERE id=?", (body.name.strip(), user["id"]))
        return _me_out(users.get_user(conn, user["id"]))


class PasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=8, max_length=200)


@app.put("/api/me/password")
def change_password(body: PasswordIn, user=Depends(current_user)):
    with get_conn() as conn:
        if not users.authenticate(conn, user["email"], body.current):
            raise HTTPException(400, "Current password is wrong")
        conn.execute("UPDATE users SET password_hash=? WHERE id=?", (users.hash_password(body.new), user["id"]))
    return {"ok": True}


@app.get("/api/geo")
def geo_options():
    """Countries and their known cities, for the location settings."""
    return geo.country_options()


@app.get("/api/config")
def config(user=Depends(current_user)):
    with get_conn() as conn:
        last_fetch = get_meta(conn, f"last_fetch:{user['id']}")
    s = user["settings"]
    exp = int(s.get("experience_years", 3))
    search = default_search(user)
    all_profiles = resume_profiles(user["resume"])
    terms = [all_profiles[k]["query"] for k in search["resumes"] if k in all_profiles and all_profiles[k]["query"]]
    terms += [q for q in search["queries"] if q.lower() not in {t.lower() for t in terms}]
    if not terms:
        terms = [all_profiles[k]["query"] for k in all_profiles if all_profiles[k]["query"]]
    places = _places(user) or [{"country": "", "city": ""}]
    return {
        "profiles": [{"key": k, "label": p["label"], "query": p["query"]} for k, p in all_profiles.items()
                     if k != "default"],
        "portal_searches": [{"query": t, "place": search_place_name(pl),
                             "links": links.portal_searches(t, pl["country"], pl.get("city", ""), exp,
                                                            not search["onsite"])}
                            for t in terms[:4] for pl in places[:4]],
        "sources": [{"key": k, "label": label, "configured": cfg() if cfg else True}
                    for k, (label, _, cfg) in SOURCES.items()],
        "my_experience": s.get("experience_years", 3),
        "jsearch": {"used": fetch_runner.jsearch_used(None if user["is_admin"] else user["id"]),
                    "limit": fetch_runner.jsearch_user_limit(user),
                    "local_pages": JSEARCH_LOCAL_PAGES},
        "days_choices": DAY_CHOICES,
        "last_fetch": last_fetch,
    }


# ================================================================ jobs
_LIST_COLS = """j.id, j.source, j.publisher, j.title, j.company, j.company_key, j.location, j.city, j.country,
j.region, j.work_mode, j.salary_min_usd, j.salary_max_usd, j.salary_text, j.exp_min, j.exp_max,
j.seniority, j.employment_type, j.posted_at, j.url, j.alt_links, j.snippet, j.skills, j.first_seen, j.last_seen,
COALESCE(c.tier, 'unknown') AS tier, c.name AS company_name, c.careers_url,
a.status, a.notes, a.resume AS app_resume, a.updated_at AS app_updated_at,
uj.query AS found_for, COALESCE(uj.hidden, 0) AS hidden, uj.found_at"""
_LIST_FROM = """FROM jobs j LEFT JOIN companies c ON c.key = j.company_key
LEFT JOIN applications a ON a.job_id = j.id AND a.user_id = ?
LEFT JOIN user_jobs uj ON uj.job_id = j.id AND uj.user_id = ?"""


class _Scorer:
    """Per-user view of a job: match score for each resume, and where it is relative to the user."""

    def __init__(self, user):
        self.skills = users.user_skills(user)
        all_profiles = resume_profiles(user["resume"])
        self.profiles = {k: all_profiles[k] for k in users.user_profiles(user)}
        self.country = user["settings"].get("country") or ""
        self.places = _places(user)
        self.countries = {p["country"] for p in self.places}

    def apply(self, d):
        d["skills"] = json.loads(d["skills"] or "[]")
        d["alt_links"] = json.loads(d["alt_links"] or "[]")
        title_skills = set(detect_skills(d["title"]))
        d["scores"] = {k: match_score(p, d["title"], d["skills"], self.skills | p["skills"], title_skills)
                       for k, p in self.profiles.items()}
        d["missing_skills"] = [s for s in d["skills"] if s not in self.skills]
        d["best_resume"] = max(d["scores"], key=d["scores"].get)
        # where it is, for this user
        if d["work_mode"] == "remote":
            d["open_to_me"] = geo.remote_open_to(d.get("region") or "", self.country) if self.country else None
            d["near_me"] = d["in_my_country"] = False
        else:
            d["open_to_me"] = None
            d["in_my_country"] = d.get("country") in self.countries
            d["near_me"] = in_locations(d.get("city"), d.get("location") or "", d.get("country"), self.places)
        d["country_name"] = geo.COUNTRIES.get(d.get("country"), {}).get("name")
        d["search_links"] = links.for_job(d)
        return d


@app.get("/api/jobs")
def list_jobs(user=Depends(current_user)):
    scorer = _Scorer(user)
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT {_LIST_COLS} {_LIST_FROM} WHERE uj.job_id IS NOT NULL OR a.job_id IS NOT NULL",
            (user["id"], user["id"])).fetchall()
    return [scorer.apply(dict(r)) for r in rows]


def _get_job(job_id, user):
    with get_conn() as conn:
        row = conn.execute(f"SELECT {_LIST_COLS}, j.description {_LIST_FROM} WHERE j.id=?",
                           (user["id"], user["id"], job_id)).fetchone()
    if not row:
        raise HTTPException(404, "Job not found")
    return _Scorer(user).apply(dict(row))


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, user=Depends(current_user)):
    return _get_job(job_id, user)


class HiddenIn(BaseModel):
    hidden: bool


@app.put("/api/jobs/{job_id}/hidden")
def hide_job(job_id: str, body: HiddenIn, user=Depends(current_user)):
    """'Not interested': take a job off your list (it can be brought back)."""
    with get_conn() as conn:
        if not conn.execute("SELECT 1 FROM jobs WHERE id=?", (job_id,)).fetchone():
            raise HTTPException(404, "Job not found")
        conn.execute("INSERT INTO user_jobs(user_id, job_id, query, hidden, found_at) VALUES(?,?,NULL,?,?) "
                     "ON CONFLICT(user_id, job_id) DO UPDATE SET hidden=excluded.hidden",
                     (user["id"], job_id, int(body.hidden), now_iso()))
    return {"ok": True, "hidden": body.hidden}


# ================================================================ fetch button
class PlaceIn(BaseModel):
    country: str = Field(min_length=2, max_length=2)
    city: str = Field(default="", max_length=80)

    @field_validator("country")
    @classmethod
    def _known(cls, v):
        v = v.upper()
        if v not in geo.COUNTRIES:
            raise ValueError("Unknown country")
        return v


class FetchIn(BaseModel):
    sources: list[str] = Field(min_length=1, max_length=20)
    resumes: list[ResumeKey] = Field(default=[], max_length=MAX_RESUMES)
    queries: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]] = \
        Field(default=[], max_length=5)
    locations: list[PlaceIn] = Field(default=[], max_length=6)
    remote: bool = True
    onsite: bool = True
    days: int = 14

    @field_validator("days")
    @classmethod
    def _days(cls, v):
        if v not in DAY_CHOICES:
            raise ValueError(f"days must be one of {DAY_CHOICES}")
        return v


@app.post("/api/fetch")
async def start_fetch(body: FetchIn, user=Depends(current_user)):
    variants = user["resume"].get("variants", {})
    resumes = [k for k in dict.fromkeys(body.resumes) if k in variants]
    queries = list(dict.fromkeys(q for q in body.queries if q))
    if not resumes and not queries:
        raise HTTPException(400, "Add something to search for: pick a resume or type a job title")
    locations = list({(l.country, l.city.strip().lower()): {"country": l.country, "city": l.city.strip()}
                      for l in body.locations}.values())
    onsite = body.onsite and bool(locations)
    if not body.remote and not onsite:
        raise HTTPException(400, "Add a location, or include remote jobs")
    sources = [k for k in dict.fromkeys(body.sources) if k in SOURCES]
    if not sources:
        raise HTTPException(400, "Pick at least one source")
    search = {"resumes": resumes, "queries": queries, "locations": locations, "remote": body.remote,
              "onsite": body.onsite, "days": body.days, "sources": sources}
    if "jsearch" in sources and jsearch.configured():
        n_terms = len(fetch_runner.search_context(search, user)["queries"])
        need = jsearch.requests_needed(n_terms, len(locations), body.remote, onsite)
        left = fetch_runner.jsearch_remaining(user)
        if need > left:
            raise HTTPException(400, f"This search needs {need} JSearch requests and you have {left} left this "
                                     "month. Use fewer search terms or places, or untick JSearch.")
    with get_conn() as conn:
        users.save_settings(conn, user["id"], {**user["settings"], "search": search})
    if not fetch_runner.start_fetch(sources, search, user):
        raise HTTPException(409, "A search is already running (maybe started by someone else). Try again in a minute.")
    return fetch_runner.STATE


@app.get("/api/fetch/status")
def fetch_status(user=Depends(current_user)):
    st = fetch_runner.STATE
    if st["user_id"] != user["id"]:  # someone else's search: don't show what they searched for
        return {"running": st["running"], "other": True, "sources": {}}
    return st


# ================================================================ application tracker
class ApplicationIn(BaseModel):
    status: Status
    notes: str = Field(default="", max_length=5000)
    resume: ResumeKey | None = None


@app.put("/api/applications/{job_id}")
def upsert_application(job_id: str, body: ApplicationIn, user=Depends(current_user)):
    with get_conn() as conn:
        if not conn.execute("SELECT 1 FROM jobs WHERE id=?", (job_id,)).fetchone():
            raise HTTPException(404, "Job not found")
        conn.execute(
            "INSERT INTO applications(user_id, job_id, status, notes, resume, updated_at) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(user_id, job_id) DO UPDATE SET status=excluded.status, notes=excluded.notes, "
            "resume=COALESCE(excluded.resume, applications.resume), updated_at=excluded.updated_at",
            (user["id"], job_id, body.status, body.notes, body.resume, now_iso()),
        )
    return _get_job(job_id, user)


@app.delete("/api/applications/{job_id}")
def delete_application(job_id: str, user=Depends(current_user)):
    with get_conn() as conn:
        conn.execute("DELETE FROM applications WHERE user_id=? AND job_id=?", (user["id"], job_id))
    return {"ok": True}


# ================================================================ companies (shared by everyone)
@app.get("/api/companies")
def list_companies(user=Depends(current_user)):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT c.*, (SELECT COUNT(*) FROM jobs j WHERE j.company_key = c.key) AS job_count "
            "FROM companies c ORDER BY CASE tier WHEN 'top' THEN 0 WHEN 'mid' THEN 1 WHEN 'startup' THEN 2 ELSE 3 END, name"
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["aliases"] = json.loads(d["aliases"] or "[]")
        d["links"] = links.for_company(d["name"], user["settings"].get("country", ""))
        out.append(d)
    return out


class CompanyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    tier: Tier
    careers_url: str | None = None
    ats: Literal["greenhouse", "lever", "ashby", "workday"] | None = None
    ats_slug: str | None = None
    key: str | None = None  # set when re-tagging a company seen in jobs


@app.post("/api/companies")
def upsert_company(body: CompanyIn, user=Depends(current_user)):
    if body.careers_url and not re.match(r"^https?://", body.careers_url):
        raise HTTPException(400, "Careers URL must start with http:// or https://")
    key = body.key or company_key(body.name)
    with get_conn() as conn:
        existing = conn.execute("SELECT 1 FROM companies WHERE key=?", (key,)).fetchone()
        if existing:
            conn.execute(
                "UPDATE companies SET tier=?, careers_url=COALESCE(?, careers_url), ats=COALESCE(?, ats), "
                "ats_slug=COALESCE(?, ats_slug) WHERE key=?",
                (body.tier, body.careers_url or None, body.ats, body.ats_slug or None, key),
            )
        else:
            conn.execute(
                "INSERT INTO companies(key, name, tier, careers_url, aliases, ats, ats_slug, custom) VALUES(?,?,?,?,?,?,?,1)",
                (key, body.name.strip(), body.tier, body.careers_url or None, "[]", body.ats, body.ats_slug or None),
            )
    return {"ok": True, "key": key}


@app.delete("/api/companies/{key}")
def delete_company(key: str, user=Depends(admin_user)):
    with get_conn() as conn:
        conn.execute("DELETE FROM companies WHERE key=? AND custom=1", (key,))
    return {"ok": True}


# ================================================================ resume editor
class Header(BaseModel):
    name: str = ""
    phone: str = ""
    email: str = ""
    linkedin: str = ""
    github: str = ""


class Project(BaseModel):
    name: str = ""
    date: str = ""
    stack: str = ""
    bullets: list[str] = []


class Job(BaseModel):
    title: str = ""
    dates: str = ""
    company: str = ""
    location: str = ""
    bullets: list[str] = []


class Education(BaseModel):
    school: str = ""
    location: str = ""
    degree: str = ""
    dates: str = ""


class Variant(BaseModel):
    label: str = Field(default="", max_length=30)  # short name, e.g. "Python"
    role: str = Field(default="", max_length=80)  # target role searched for, e.g. "Python developer"
    summary: str = ""
    skills: list[tuple[str, list[str]]] = []
    projects: list[Project] = []
    experience: list[Job] = []


class ResumeIn(BaseModel):
    header: Header
    variants: dict[ResumeKey, Variant] = Field(max_length=MAX_RESUMES)
    education: list[Education] = []
    achievements: list[str] = []


def _clean_resume(body: ResumeIn) -> dict:
    """Drop empty rows so half-filled editor rows don't print as blank lines."""
    d = body.model_dump()
    for k, v in d["variants"].items():
        v["label"] = v["label"].strip() or resume_label(k, {**v, "label": ""})
        v["role"] = v["role"].strip() or resume_role(k, {**v, "role": ""})
        v["skills"] = [[c.strip(), [i.strip() for i in items if i.strip()]] for c, items in v["skills"] if c.strip() or items]
        v["projects"] = [dict(p, bullets=[b.strip() for b in p["bullets"] if b.strip()]) for p in v["projects"] if p["name"].strip()]
        v["experience"] = [dict(e, bullets=[b.strip() for b in e["bullets"] if b.strip()]) for e in v["experience"] if e["title"].strip() or e["company"].strip()]
    d["education"] = [e for e in d["education"] if e["school"].strip() or e["degree"].strip()]
    d["achievements"] = [a.strip() for a in d["achievements"] if a.strip()]
    return d


@app.get("/api/me/resume")
def get_resume(user=Depends(current_user)):
    return user["resume"]


@app.put("/api/me/resume")
def save_resume(body: ResumeIn, user=Depends(current_user)):
    resume = _clean_resume(body)
    with get_conn() as conn:
        users.save_resume(conn, user["id"], resume)
        # every resume you have is searched and scored
        users.save_settings(conn, user["id"], {**user["settings"], "profiles": list(resume["variants"].keys())})
        return _me_out(users.get_user(conn, user["id"]))


@app.post("/api/me/resume/parse")
async def parse_resume(variant: ResumeKey = Form(...), file: UploadFile = File(...), user=Depends(current_user)):
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "PDF is too large (max 5 MB)")
    if not data.startswith(b"%PDF"):
        raise HTTPException(400, "That doesn't look like a PDF file")
    try:
        parsed = parse_resume_pdf(data)
    except Exception:
        raise HTTPException(400, "Couldn't read text from this PDF. If it's a scanned image, fill the form in by hand.")
    with get_conn() as conn:
        users.save_file(conn, user["id"], f"resume_{variant}", file.filename or f"resume_{variant}.pdf", data)
    v = parsed.get("variant") or {}
    v["role"] = guess_role(v)
    v["label"] = resume_label(variant, {**v, "label": ""})
    return parsed


class PreviewIn(BaseModel):
    resume: ResumeIn
    variant: ResumeKey


@app.post("/api/me/resume/preview")
def preview_resume(body: PreviewIn, user=Depends(current_user)):
    resume = _clean_resume(body.resume)
    if body.variant not in resume["variants"]:
        raise HTTPException(400, "That resume version is empty")
    pdf = build_resume_pdf(resume, body.variant)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="preview.pdf"'})


@app.get("/api/me/resume-original/{variant}")
def original_resume(variant: ResumeKey, user=Depends(current_user)):
    with get_conn() as conn:
        f = users.get_file(conn, user["id"], f"resume_{variant}")
    if not f:
        raise HTTPException(404, "No uploaded PDF for this resume")
    name, data = f
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ================================================================ tailored resume download
@app.get("/api/jobs/{job_id}/resume-skills")
def job_resume_skills(job_id: str, user=Depends(current_user)):
    """The job's major skills, and which of them are already on your resumes."""
    job = _get_job(job_id, user)
    have = resume_has(user["resume"])
    return {"best": job.get("best_resume"),
            "skills": [{"name": k, "have": k in have} for k in job_major_skills(job)]}


@app.get("/api/resume/{base}")
def download_resume(base: ResumeKey, job_id: str | None = None, inline: bool = False,
                    skills: str | None = None, user=Depends(current_user)):
    variants = user["resume"].get("variants", {})
    if not variants:
        raise HTTPException(400, "Add your resume first (Profile → Resume)")
    job = _get_job(job_id, user) if job_id else None
    if job:
        job["description"] = job.get("description") or ""
    if base == "auto":
        base = job["best_resume"] if job else next(iter(variants))
    if base not in variants:
        base = next(iter(variants))
    # skills: comma-separated names you picked for this job (only known skill names are accepted)
    focus = None
    if job and skills is not None:
        focus = [k for k in dict.fromkeys(x.strip() for x in skills.split(",")) if k in SKILL_PATTERNS]
    pdf = build_resume_pdf(user["resume"], base, job, focus)
    name = resume_filename(user["resume"].get("header", {}).get("name") or user["name"], base, job)
    disp = "inline" if inline else "attachment"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'{disp}; filename="{name}"'})


# ================================================================ health
@app.get("/api/health")
def health():
    return {"ok": True}

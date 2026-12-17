"""Accounts, login sessions and per-user data (settings, resume, skills)."""

import base64
import hashlib
import hmac
import json
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request

from .config import DEFAULT_CITY, DEFAULT_COUNTRY, SESSION_DAYS
from .db import get_conn, now_iso
from .normalize import detect_skills
from .profiles import user_profiles as resume_profiles

COOKIE = "jh_session"
DEFAULT_SETTINGS = {"experience_years": 3, "country": DEFAULT_COUNTRY, "city": DEFAULT_CITY}


def empty_resume():
    return {"header": {"name": "", "phone": "", "email": "", "linkedin": "", "github": ""},
            "variants": {}, "education": [], "achievements": []}


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt_hex, h_hex = stored.split("$")
        h = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), h_hex)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- users
def _row_to_user(row):
    if not row:
        return None
    u = dict(row)
    u["settings"] = {**DEFAULT_SETTINGS, **json.loads(u.get("settings") or "{}")}
    u["resume"] = {**empty_resume(), **json.loads(u.get("resume") or "{}")}
    u.pop("password_hash", None)
    return u


def get_user(conn, user_id):
    return _row_to_user(conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone())


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def create_user(conn, email, password, name, is_admin=False):
    email = normalize_email(email)
    if not EMAIL_RE.match(email):
        raise ValueError("That doesn't look like an email address")
    if len(password) < 8:
        raise ValueError("The password needs at least 8 characters")
    if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        raise ValueError("There's already an account with that email")
    uid = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO users(id, email, name, password_hash, is_admin, settings, resume, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (uid, email, name.strip() or email.split("@")[0], hash_password(password), int(is_admin),
         json.dumps(DEFAULT_SETTINGS), json.dumps(empty_resume()), now_iso()),
    )
    return uid


def find_user_id(conn, email):
    row = conn.execute("SELECT id FROM users WHERE email=?", (normalize_email(email),)).fetchone()
    return row["id"] if row else None


def authenticate(conn, email, password):
    row = conn.execute("SELECT * FROM users WHERE email=?", (normalize_email(email),)).fetchone()
    if row and verify_password(password, row["password_hash"]):
        return _row_to_user(row)
    return None


def save_settings(conn, user_id, settings):
    conn.execute("UPDATE users SET settings=? WHERE id=?", (json.dumps(settings), user_id))


def save_resume(conn, user_id, resume):
    conn.execute("UPDATE users SET resume=? WHERE id=?", (json.dumps(resume), user_id))


def save_file(conn, user_id, kind, filename, data: bytes):
    conn.execute(
        "INSERT INTO user_files(user_id, kind, filename, data_b64, uploaded_at) VALUES(?,?,?,?,?) "
        "ON CONFLICT(user_id, kind) DO UPDATE SET filename=excluded.filename, data_b64=excluded.data_b64, "
        "uploaded_at=excluded.uploaded_at",
        (user_id, kind, filename, base64.b64encode(data).decode(), now_iso()),
    )


def get_file(conn, user_id, kind):
    row = conn.execute("SELECT filename, data_b64 FROM user_files WHERE user_id=? AND kind=?", (user_id, kind)).fetchone()
    return (row["filename"], base64.b64decode(row["data_b64"])) if row else None


def list_files(conn, user_id):
    return {r["kind"]: {"filename": r["filename"], "uploaded_at": r["uploaded_at"]} for r in
            conn.execute("SELECT kind, filename, uploaded_at FROM user_files WHERE user_id=?", (user_id,))}


# ---------------------------------------------------------------- what a user's resume says
def resume_text(resume, variant=None) -> str:
    parts = []
    variants = resume.get("variants", {})
    for key, v in variants.items():
        if variant and key != variant:
            continue
        parts.append(v.get("summary", ""))
        parts += [f"{c}: {', '.join(items)}" for c, items in v.get("skills", [])]
        for p in v.get("projects", []):
            parts += [p.get("name", ""), p.get("stack", ""), *p.get("bullets", [])]
        for e in v.get("experience", []):
            parts += [e.get("title", ""), *e.get("bullets", [])]
    parts += resume.get("achievements", [])
    return "\n".join(parts)


def user_skills(user) -> set[str]:
    """Skills found anywhere on the user's resumes. Drives match scores and 'missing skills'."""
    skills = set(detect_skills(resume_text(user["resume"])))
    if {"Node.js", "Express", "MongoDB", "React"} <= skills:
        skills.add("MERN")
    return skills


def user_profiles(user) -> list[str]:
    """The resume keys this user searches and scores with ("default" until they add a resume)."""
    available = list(resume_profiles(user["resume"]).keys())
    chosen = [p for p in user["settings"].get("profiles", []) if p in available]
    return chosen or available


def location_ready(user) -> bool:
    s = user["settings"]
    return bool(s.get("country"))


# ---------------------------------------------------------------- sessions
def create_session(conn, user_id) -> str:
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
    conn.execute("INSERT INTO sessions(token, user_id, expires_at) VALUES(?,?,?)", (token, user_id, expires))
    conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now_iso(),))
    return token


def delete_session(conn, token):
    conn.execute("DELETE FROM sessions WHERE token=?", (token,))


def current_user(request: Request):
    """FastAPI dependency: the logged-in user, or 401."""
    token = request.cookies.get(COOKIE)
    if token:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token=? AND s.expires_at > ?",
                (token, now_iso()),
            ).fetchone()
            if row:
                return _row_to_user(row)
    raise HTTPException(401, "Please log in")


def admin_user(request: Request):
    user = current_user(request)
    if not user["is_admin"]:
        raise HTTPException(403, "Admins only")
    return user



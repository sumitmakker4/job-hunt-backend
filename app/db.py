"""Database access. SQLite locally; Postgres (e.g. Neon) when DATABASE_URL is set.

All SQL in the app uses "?" placeholders and portable syntax; the Postgres
wrapper converts placeholders to "%s".
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import DATABASE_URL, DB_PATH

IS_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    dedup_key TEXT NOT NULL,
    source TEXT NOT NULL,
    publisher TEXT,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    company_key TEXT NOT NULL,
    location TEXT,
    city TEXT,
    country TEXT,
    region TEXT,
    work_mode TEXT,
    salary_min_usd REAL,
    salary_max_usd REAL,
    salary_text TEXT,
    exp_min REAL,
    exp_max REAL,
    seniority TEXT,
    employment_type TEXT,
    posted_at TEXT,
    url TEXT NOT NULL,
    alt_links TEXT DEFAULT '[]',
    snippet TEXT,
    description TEXT,
    skills TEXT DEFAULT '[]',
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_dedup ON jobs(dedup_key);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_admin INTEGER DEFAULT 0,
    settings TEXT DEFAULT '{}',
    resume TEXT DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS applications (
    user_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    status TEXT NOT NULL,
    notes TEXT DEFAULT '',
    resume TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, job_id)
);

-- the jobs each person's searches found (their job list), and the ones they've hidden
CREATE TABLE IF NOT EXISTS user_jobs (
    user_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    query TEXT,
    hidden INTEGER DEFAULT 0,
    found_at TEXT NOT NULL,
    PRIMARY KEY (user_id, job_id)
);

CREATE TABLE IF NOT EXISTS user_files (
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    filename TEXT NOT NULL,
    data_b64 TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    PRIMARY KEY (user_id, kind)
);

CREATE TABLE IF NOT EXISTS companies (
    key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    tier TEXT NOT NULL,
    careers_url TEXT,
    aliases TEXT DEFAULT '[]',
    ats TEXT,
    ats_slug TEXT,
    custom INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- connections
class _PgConn:
    """Makes a psycopg connection look like sqlite3's: execute(sql with ?, params)."""

    def __init__(self, conn):
        self._c = conn

    @staticmethod
    def _q(sql):
        return sql.replace("?", "%s")

    def execute(self, sql, params=()):
        return self._c.execute(self._q(sql), params)

    def executemany(self, sql, seq):
        with self._c.cursor() as cur:
            cur.executemany(self._q(sql), list(seq))

    def executescript(self, script):
        for stmt in (s.strip() for s in script.split(";")):
            if stmt:
                self._c.execute(stmt)


_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(
            DATABASE_URL, min_size=1, max_size=5, open=True,
            kwargs={"row_factory": dict_row, "prepare_threshold": None},
            check=ConnectionPool.check_connection,  # Neon closes idle connections
        )
    return _pool


@contextmanager
def get_conn():
    if IS_PG:
        with _get_pool().connection() as c:  # commits on success, rolls back on error
            yield _PgConn(c)
        return
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------- setup
def _columns(conn, table):
    if IS_PG:
        return {r["column_name"] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name=?", (table,)).fetchall()}
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _migrate_worldwide(conn):
    """Databases from the India-only version: add country/region/USD salary and fill them in."""
    cols = _columns(conn, "jobs")
    if not cols or "country" in cols:
        return
    from .normalize import classify_location

    for col, typ in (("country", "TEXT"), ("region", "TEXT"), ("salary_min_usd", "REAL"), ("salary_max_usd", "REAL")):
        conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} {typ}")
    rows = conn.execute("SELECT id, location, title, work_mode, salary_min_lpa, salary_max_lpa FROM jobs").fetchall()
    updates = []
    for r in rows:
        loc = r["location"] or ""
        region = None
        if r["work_mode"] == "remote" and loc.endswith(")") and "(" in loc:  # saved as "Remote (USA only)"
            loc, region = loc[: loc.rindex("(")].strip(), loc[loc.rindex("(") + 1: -1]
        c = classify_location(loc, r["title"], is_remote=r["work_mode"] == "remote",
                              workplace=r["work_mode"] if r["work_mode"] == "hybrid" else None, region=region)
        usd = lambda lpa: round(lpa * 1e5 * 0.0114) if lpa is not None else None
        updates.append((c["country"], c["region"], c["city"], usd(r["salary_min_lpa"]), usd(r["salary_max_lpa"]), r["id"]))
    if updates:
        conn.executemany("UPDATE jobs SET country=?, region=?, city=?, salary_min_usd=?, salary_max_usd=? WHERE id=?", updates)


def init_db():
    from .companies_seed import seed_companies

    with get_conn() as conn:
        _migrate_worldwide(conn)
        if "username" in _columns(conn, "users") and "email" not in _columns(conn, "users"):
            conn.execute("ALTER TABLE users RENAME COLUMN username TO email")  # accounts used to have usernames
        new_user_jobs = "user_id" not in _columns(conn, "user_jobs") and bool(_columns(conn, "jobs"))
        conn.executescript(SCHEMA)
        if new_user_jobs:
            # before per-person job lists, everyone saw every job: keep it that way for existing accounts
            conn.execute("INSERT INTO user_jobs(user_id, job_id, query, hidden, found_at) "
                         "SELECT u.id, j.id, NULL, 0, j.first_seen FROM users u CROSS JOIN jobs j WHERE 1=1 "
                         "ON CONFLICT(user_id, job_id) DO NOTHING")
        seed_companies(conn)
        if not conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            print("\n  No accounts yet. Create one with:  python -m app.manage create-user --admin\n", flush=True)


def get_meta(conn, key, default=None):
    row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_meta(conn, key, value):
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value)),
    )

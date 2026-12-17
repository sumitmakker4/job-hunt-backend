"""Manage accounts. People log in with their email and password; there is no sign-up page,
so accounts are made here. Run in the backend folder:

    docker compose run --rm api python -m app.manage <command>      (with Docker)
    .venv/bin/python -m app.manage <command>                          (without Docker)

Commands:
    create-user [--admin]     asks for name, email and password
    list-users
    set-password <email>      e.g. for a forgotten password (logs that person out everywhere)
    set-email <email> <new-email>
    delete-user <email>       deletes the account and everything in it

It uses the database in DATABASE_URL (backend/.env). To manage the server's database from your
computer, give its URL for one command:

    DATABASE_URL='postgresql://...' docker compose run --rm api python -m app.manage create-user
"""

import getpass
import sys

from . import users
from .db import get_conn, init_db


def _ask(prompt, check=None):
    while True:
        value = input(prompt).strip()
        problem = check(value) if check else (None if value else "Required")
        if not problem:
            return value
        print(f"  {problem}")


def _ask_password():
    while True:
        p1 = getpass.getpass("Password (8+ characters): ")
        if len(p1) < 8:
            print("  Too short.")
            continue
        if p1 == getpass.getpass("Repeat password: "):
            return p1
        print("  Didn't match, try again.")


def _email_check(conn):
    def check(value):
        if not users.EMAIL_RE.match(users.normalize_email(value)):
            return "That doesn't look like an email address"
        if users.find_user_id(conn, value):
            return "There's already an account with that email"
        return None
    return check


def _user(conn, email):
    uid = users.find_user_id(conn, email)
    if not uid:
        sys.exit(f"No account with the email {email}")
    return uid


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    init_db()
    cmd, args = argv[0], argv[1:]
    with get_conn() as conn:
        if cmd == "create-user":
            name = _ask("Name: ")
            email = users.normalize_email(_ask("Email: ", _email_check(conn)))
            password = _ask_password()
            users.create_user(conn, email, password, name, is_admin="--admin" in args)
            print(f"Created {'admin ' if '--admin' in args else ''}account for {name} <{email}>.")
        elif cmd == "list-users":
            rows = conn.execute("SELECT email, name, is_admin, created_at FROM users ORDER BY created_at").fetchall()
            if not rows:
                print("No accounts yet.")
            for r in rows:
                print(f"{r['email']:<35} {r['name']:<28} {'admin' if r['is_admin'] else '':<6} {r['created_at'][:10]}")
        elif cmd == "set-password" and args:
            uid = _user(conn, args[0])
            conn.execute("UPDATE users SET password_hash=? WHERE id=?", (users.hash_password(_ask_password()), uid))
            conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
            print("Password changed. That person is logged out everywhere.")
        elif cmd == "set-email" and len(args) == 2:
            uid = _user(conn, args[0])
            problem = _email_check(conn)(args[1])
            if problem:
                sys.exit(problem)
            conn.execute("UPDATE users SET email=? WHERE id=?", (users.normalize_email(args[1]), uid))
            print("Email changed.")
        elif cmd == "delete-user" and args:
            uid = _user(conn, args[0])
            if input(f"Delete {args[0]} with their resumes, job list and tracker? Type yes: ").strip() == "yes":
                for t in ("applications", "sessions", "user_files", "user_jobs"):
                    conn.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
                conn.execute("DELETE FROM users WHERE id=?", (uid,))
                print("Deleted.")
        else:
            print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])

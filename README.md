# Job Hunt: backend

The API for Job Hunt, a self-hosted job search dashboard for any kind of job, anywhere in the world. Search job boards and company career
sites for the roles you want in several cities at once, see the **big companies first**, check how well each job
matches your resume, and download a resume tailored to each job, in your own resume's layout.

Free and open source (MIT). It has two parts, each in its own repo:

| Repo | What | Local address |
|---|---|---|
| [job-hunt-backend](https://github.com/sumitmakker4/job-hunt-backend) | Python API (FastAPI) + Postgres | http://localhost:8010 |
| [job-hunt-frontend](https://github.com/sumitmakker4/job-hunt-frontend) | React app (Vite) | http://localhost:5180 |

## Features

- **Find jobs:** search for your resume's role and/or any job titles you type ("Product manager", "Staff nurse",
  "React developer"), in up to 6 cities or whole countries at once, plus remote, posted within the last day to month.
  Your last search is remembered. Sources:
  - free remote job boards (Remotive, RemoteOK, Himalayas, Arbeitnow)
  - about 50 company career sites with public job feeds (Greenhouse, Lever, Ashby, Workday)
  - optionally **JSearch** (LinkedIn, Indeed, Glassdoor and more, worldwide) and **Adzuna** (19 countries), with free API keys
- **Anywhere:** a city covers its whole metro area (e.g. *Delhi NCR* includes Noida and Gurugram; *San Francisco Bay
  Area* includes San Jose and Palo Alto). Remote jobs are checked against their restrictions ("US only", "EMEA",
  "Worldwide") using the country you live in, so you only see ones open to you.
- **Your own job list:** each person sees the jobs their searches found, labelled with the search that found them.
  Hide the ones you're not interested in (they can be brought back).
- **Big companies first:** jobs are grouped into top companies → mid-size → startups → others. About 175 companies
  come pre-sorted into tiers (global big tech, banks, consultancies, Indian IT and product companies, well-known
  startups), and you can re-tier any company or add your own.
- **Up to 2 resumes per person** (optional), e.g. "Backend" and "Frontend". Upload a PDF and it's read into an
  editable form. Each resume has a **target role** you can search for in one click, and its own match score on every job.
- **Tailored resume for every job:** pick the job's major skills (detected from the posting) and download a PDF where
  the Skills section and summary name those skills, and the most relevant projects and bullets come first. Same
  layout as your resume, and nothing is invented: a skill you don't have is only added if you tick it yourself.
- **Filters and sorting:** work mode, near you / your country / anywhere, salary (shown in your currency), experience,
  seniority, date posted, source, match score and status.
- **Application tracker:** Saved → Applied → Interview → Offer / Rejected, with notes. Nothing is marked "Applied"
  automatically; you set the status yourself.
- **Portal search:** one-click searches on LinkedIn, Indeed, Glassdoor and Google Jobs for your role and city, plus
  local boards where they exist (Naukri and Foundit in India, Reed in the UK, Seek in Australia, StepStone in Germany).
- **Accounts:** everyone logs in with their email and password, and has their own resumes, searches and tracker.
  There's no public sign-up: you create accounts with a command (see [Accounts](#accounts)).

## Quick start (Docker)

```bash
git clone https://github.com/sumitmakker4/job-hunt-backend.git
cd job-hunt-backend
cp .env.example .env              # optional settings: API keys, database. The defaults work.
docker compose up --build         # API on http://localhost:8010, plus a Postgres container
```

Code changes reload automatically. Then create your account (asks for name, email and password):

```bash
docker compose run --rm api python -m app.manage create-user --admin
```

and start the [frontend](https://github.com/sumitmakker4/job-hunt-frontend), which forwards `/api` here.

The Postgres container keeps its data between restarts. To use a hosted database instead (e.g. a free
[Neon](https://neon.tech) one), set `DATABASE_URL` in `.env`.

### Without Docker

Python 3.11+. Without `DATABASE_URL`, a SQLite file (`jobs.db`) is used.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8010 --reload
```

## Accounts

People log in with their email and password. Accounts are stored in the database, and there's no sign-up page:
you create them with a command in this folder. It asks for the name, email and password.

```bash
cd backend
docker compose run --rm api python -m app.manage create-user --admin   # you (admins can delete companies)
docker compose run --rm api python -m app.manage create-user           # a friend
docker compose run --rm api python -m app.manage list-users
docker compose run --rm api python -m app.manage set-password <email>   # forgotten password
docker compose run --rm api python -m app.manage set-email <email> <new-email>
docker compose run --rm api python -m app.manage delete-user <email>
```

These use the database in `.env`. To make an account on the **server's** database from your computer,
put its URL in front of the command:

```bash
DATABASE_URL='postgresql://…' docker compose run --rm api python -m app.manage create-user --admin
```

Without Docker, use `.venv/bin/python -m app.manage …` instead of `docker compose run --rm api python -m app.manage …`.
People can change their own password on the Profile page.

## API keys (optional, free)

The app works without any keys, but then it only searches remote job boards and company career sites, which are
mostly tech jobs. A JSearch key adds any kind of job in any city.

| Key | Where to get it | What it adds |
|---|---|---|
| `RAPIDAPI_KEY` | [rapidapi.com](https://rapidapi.com) → search **JSearch** → subscribe to the free **Basic** plan → copy the `X-RapidAPI-Key` | Listings from LinkedIn, Indeed, Glassdoor and more, for any job in any country. Free plan ≈ 200 requests a month. A search uses, per search term, 1 request per place plus 1 for remote (the dialog shows the cost before you search). |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | [developer.adzuna.com](https://developer.adzuna.com) → Dashboard | Jobs in your city in 19 countries (US, UK, Canada, Australia, India, Germany, France, Netherlands, ...), often with salaries. |

Put them in `.env` and restart. In the app, **Find jobs → Sources** shows which ones are active.

## Configuration

Every setting lives in `.env` (or the host's environment variables). See
[`.env.example`](.env.example) for the full list with explanations.

| Variable | Default | |
|---|---|---|
| `DEFAULT_COUNTRY`, `DEFAULT_CITY` | empty | Starting location for new accounts. |
| `DATABASE_URL` | empty | Postgres URL. Empty = the Postgres container (Docker) or a SQLite file `jobs.db` (without Docker). |
| `COOKIE_SECURE` | `false` | Set `true` when served over https. |
| `JSEARCH_LOCAL_PAGES` | `2` | JSearch result pages when a search has just one place (each = 1 request). |
| `JSEARCH_MONTHLY_LIMIT` / `JSEARCH_USER_LIMIT` | `200` / `60` | JSearch quota for the server / for each non-admin user. |
| `STALE_DAYS` | `60` | Untracked jobs not seen for this long are deleted. |

## Deploy

### Render + Neon (free, no card)

1. **Database:** create a free project on [Neon](https://neon.tech) in the region closest to you, and copy its
   connection string (`postgresql://…?sslmode=require`).
2. **API:** on [Render](https://render.com), **New + → Blueprint** → pick this repo. It reads `render.yaml` and
   creates **job-hunt-api** (Docker). Fill in `DATABASE_URL` and any API keys.
3. **Your account:** create it in the Neon database from your computer:
   ```bash
   DATABASE_URL='postgresql://…' docker compose run --rm api python -m app.manage create-user --admin
   ```
4. **Frontend:** deploy [job-hunt-frontend](https://github.com/sumitmakker4/job-hunt-frontend) and point it at this
   API's address.

The free API sleeps after 15 minutes without visits; the next visit takes 30–60 seconds to wake it. Data is in Neon,
so nothing is lost. Change `region` in `render.yaml` if Singapore isn't close to you.

### Your own server

```bash
docker build -t job-hunt-api .
docker run -d --env-file .env -p 8010:8010 job-hunt-api
```

Set `DATABASE_URL` to your Postgres, and `COOKIE_SECURE=true` when the site is served over https.

## Development

| What | Where |
|---|---|
| Job sources | `app/fetchers/` (one file per kind; register new ones in `fetchers/__init__.py`) |
| Countries, cities, currencies, remote-region rules | `app/geo.py` |
| Skills detected in postings, salary parsing, match score | `app/normalize.py` |
| How a resume becomes a search (role → queries) | `app/profiles.py` |
| Whether a job fits a search term, and a place | `app/search.py` |
| Company list, tiers and job-feed slugs | `app/companies_seed.py` |
| Resume PDF layout and tailoring / reading uploaded PDFs | `app/resume_pdf.py` / `app/resume_parse.py` |

## Good to know

- LinkedIn, Indeed and similar sites don't allow automated fetching; their jobs come through JSearch, and the
  Portal search page links to their own search.
- Some company sites use bot protection. Those show a warning after a fetch, and their careers page link still works.
  This app doesn't try to get around it.
- Each person's job list, searches, resumes, trackers and notes are private to them. Job details are stored once per
  server, so two people who find the same job share it. Only one search runs at a time on a server.
- Salaries in other currencies are converted with fixed approximate rates (`app/geo.py`), so treat them as
  ballpark figures.
- Always read a tailored resume before you send it.

## License

[MIT](LICENSE)

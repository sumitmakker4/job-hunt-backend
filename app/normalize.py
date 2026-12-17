"""Turns raw jobs from any source into one clean shape: location, work mode,
salary (yearly, in USD), experience, skills and the match score for each resume."""

import hashlib
import html
import re
from datetime import datetime, timezone

from .companies_seed import company_key
from .geo import USD_PER, parse_location

# ---------------------------------------------------------------- text helpers
_TAG = re.compile(r"<[^>]+>")


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = html.unescape(html.unescape(s))  # some feeds double-escape
    s = re.sub(r"<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", s, flags=re.I)
    s = _TAG.sub(" ", s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def fix_mojibake(s: str) -> str:
    if s and ("Ã" in s or "â\x80" in s or "Â" in s):
        try:
            return s.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return s
    return s


# ---------------------------------------------------------------- developer job filter
_DEV_TITLE = re.compile(
    r"develop|engineer|programmer|\bsde\b|\bswe\b|full[\s-]?stack|back[\s-]?end|front[\s-]?end|"
    r"software|\bmern\b|\bmean\b|node|python|django|fastapi|react|javascript|web\s*dev|\bai\b|\bllm\b|tech(nical)? lead|"
    r"\bjava\b|golang|ruby|rails|php|laravel|\.net|c#|rust|kotlin|swift|ios|android|flutter|devops|\bsre\b|"
    r"data engineer|ml engineer|machine learning",
    re.I,
)
_NOT_DEV = re.compile(
    r"\b(sales|business development|\bbdr\b|\bsdr\b|account (executive|manager)|marketing|recruit|talent|\bhr\b|human resources|customer success|"
    r"support (specialist|agent|representative)|mechanical|civil|electrical|chemical|hardware|asic|analog|\brf\b|"
    r"manufacturing|field engineer|process engineer|"
    r"network engineer|solutions? engineer|sales engineer|pre-?sales|data entry|trainer|tutor|writer|"
    r"verification|physical design|director|vice president|\bvp\b|head of|manager)\b",
    re.I,
)


def is_dev_job(title: str) -> bool:
    return bool(_DEV_TITLE.search(title or "")) and not _NOT_DEV.search(title or "")


# ---------------------------------------------------------------- location
def classify_location(location: str, title: str = "", is_remote: bool | None = None,
                      workplace: str | None = None, region: str | None = None):
    """Work mode, city and country of a job. `region` is a remote job's restriction ("USA only")."""
    loc = location or ""
    text = f"{loc} {title or ''} {workplace or ''}".lower()
    if "hybrid" in text:
        mode = "hybrid"
    elif is_remote or re.search(r"\bremote\b|work from home|\bwfh\b|anywhere|worldwide", text):
        mode = "remote"
    else:
        mode = "onsite"
    city, country = parse_location(loc)
    if mode == "remote":
        # for remote jobs the location usually *is* the restriction ("Remote - US")
        reg = region if region is not None else re.sub(r"(?i)\b(remote|fully|100%)\b[\s:(-]*", "", loc).strip(" ,-()")
        return {"city": None, "country": country, "work_mode": mode, "region": (reg or "").strip()[:300]}
    return {"city": city, "country": country, "work_mode": mode, "region": ""}


# ---------------------------------------------------------------- salary (to USD per year)
PERIOD_TO_YEAR = {"year": 1, "annual": 1, "yearly": 1, "month": 12, "monthly": 12, "week": 52,
                  "weekly": 52, "day": 260, "daily": 260, "hour": 2080, "hourly": 2080}
_CUR_SYMBOLS = [("₹", "INR"), ("rs.", "INR"), ("inr", "INR"), ("lpa", "INR"), ("lakh", "INR"),
                ("a$", "AUD"), ("c$", "CAD"), ("s$", "SGD"), ("nz$", "NZD"), ("hk$", "HKD"), ("r$", "BRL"),
                ("$", "USD"), ("usd", "USD"), ("€", "EUR"), ("eur", "EUR"), ("£", "GBP"), ("gbp", "GBP"),
                ("cad", "CAD"), ("aud", "AUD"), ("sgd", "SGD"), ("chf", "CHF"), ("sek", "SEK"), ("nok", "NOK"),
                ("dkk", "DKK"), ("pln", "PLN"), ("zł", "PLN"), ("aed", "AED"), ("¥", "JPY"), ("jpy", "JPY")]


def to_usd(amount_min, amount_max, currency="USD", period="year", guess=True):
    """(min, max) yearly salary in USD, or (None, None)."""
    vals = [v for v in (amount_min, amount_max) if v not in (None, "", 0, "0")]
    if not vals:
        return None, None
    try:
        lo = float(amount_min) if amount_min not in (None, "", 0, "0") else float(vals[0])
        hi = float(amount_max) if amount_max not in (None, "", 0, "0") else lo
    except (TypeError, ValueError):
        return None, None
    cur = (currency or "USD").upper()
    rate = USD_PER.get(cur)
    if rate is None:
        return None, None
    per = (period or "year").lower()
    mult = PERIOD_TO_YEAR.get(per, 1)
    # guess the period when the feed didn't say it clearly (amounts in USD terms)
    if guess and per in ("year", "annual", "yearly"):
        hi_usd = hi * rate
        if hi_usd < 300:
            mult = 2080  # hourly
        elif hi_usd < 25000 and cur not in ("INR", "PKR", "BDT", "NGN", "EGP", "VND", "IDR", "PHP"):
            mult = 12  # monthly
        elif cur == "INR" and hi < 150000:
            mult = 12  # monthly INR
    lo_u, hi_u = lo * mult * rate, hi * mult * rate
    if hi_u < 500 or lo_u > 3_000_000:  # nonsense
        return None, None
    return round(lo_u), round(hi_u)


_NUM = r"(\d+(?:[.,]\d+)?)\s*(k|m|lpa|lakhs?|l\b|cr)?"


def parse_salary_text(text: str):
    """Parse things like '$80k - $120k', '€50,000–70,000', '12-18 LPA', '$40/hour'."""
    if not text:
        return None, None
    t = text.lower().replace(",", "")
    cur = "USD"
    for sym, c in _CUR_SYMBOLS:
        if sym in t:
            cur = c
            break
    period = "year"
    if re.search(r"/\s*h(ou)?r|per hour|hourly|an hour", t):
        period = "hour"
    elif re.search(r"/\s*mo(nth)?|per month|monthly|p\.m\.", t):
        period = "month"
    nums = re.findall(_NUM, t)
    vals = []
    for n, suffix in nums[:2]:
        v = float(n)
        if suffix == "k":
            v *= 1000
        elif suffix == "m":
            v *= 1_000_000
        elif suffix in ("lpa", "lakh", "lakhs", "l"):
            v *= 100_000
            cur = "INR"
        elif suffix == "cr":
            v *= 10_000_000
            cur = "INR"
        vals.append(v)
    if not vals:
        return None, None
    # "12-18 LPA": suffix only on the last number
    if len(vals) == 2 and vals[1] >= 100_000 and vals[0] < 100 and cur == "INR":
        vals[0] *= 100_000
    if len(vals) == 2 and vals[1] >= 1000 and vals[0] < 1000 and "k" in t:
        vals[0] *= 1000
    return to_usd(vals[0], vals[-1], cur, period)


# ---------------------------------------------------------------- experience & seniority
_EXP_PATTERNS = [
    re.compile(r"(\d{1,2})(?:\.\d)?\s*\+?\s*(?:-|–|to)\s*(\d{1,2})\s*\+?\s*(?:years|yrs|year|yr)", re.I),
    re.compile(r"(?:minimum|at least|min\.?|over)\s*(?:of\s*)?(\d{1,2})\s*\+?\s*(?:years|yrs)", re.I),
    re.compile(r"(\d{1,2})\s*\+\s*(?:years|yrs)", re.I),
    re.compile(r"(\d{1,2})\s*(?:years|yrs)['’]?\s*(?:of\s+)?(?:\w+\s+){0,3}?(?:experience|exp\b)", re.I),
]


def parse_experience(text: str):
    for i, pat in enumerate(_EXP_PATTERNS):
        m = pat.search(text or "")
        if m:
            lo = float(m.group(1))
            hi = float(m.group(2)) if i == 0 else None
            if lo <= 20 and (hi is None or (lo <= hi <= 25)):
                return lo, hi
    return None, None


def seniority(title: str) -> str:
    t = (title or "").lower()
    if re.search(r"\bintern(ship)?\b|trainee|fresher", t):
        return "intern"
    if re.search(r"\b(staff|principal|distinguished|architect|lead|head)\b", t):
        return "lead"
    if re.search(r"\b(senior|sr\.?|iii|iv)\b", t):
        return "senior"
    if re.search(r"\b(junior|jr\.?|associate|entry|graduate)\b", t):
        return "junior"
    return "mid"


# ---------------------------------------------------------------- skills & match score
SKILL_PATTERNS = {
    "Node.js": r"\bnode(?:\.?js)?\b",
    "Express": r"\bexpress\.?js\b|node(?:\.?js)?\s*(?:/|,|and|&)\s*express\b|\bexpress\s+framework",
    "MERN": r"\bmern\b",
    "NestJS": r"\bnest\.?js\b",
    "JavaScript": r"\bjavascript\b|\bes6\b",
    "TypeScript": r"\btypescript\b",
    "React": r"\breact(?:\.?js)?\b(?!\s*native)",
    "React Native": r"\breact\s*native\b",
    "Next.js": r"\bnext\.?js\b",
    "Redux": r"\bredux\b",
    "Angular": r"\bangular(?:js)?\b",
    "Vue": r"\bvue(?:\.?js)?\b",
    "Python": r"\bpython\b",
    "FastAPI": r"\bfast\s?api\b",
    "Django": r"\bdjango\b",
    "Flask": r"\bflask\b",
    "LangChain/LangGraph": r"\blang(?:chain|graph)\b",
    "LLM/GenAI": r"\bllms?\b|\bgen(?:erative)?\s?ai\b|\bopenai\b|\bagentic\b|\bai agents?\b",
    "PostgreSQL": r"\bpostgre(?:s|sql)?\b",
    "MySQL": r"\bmysql\b",
    "MongoDB": r"\bmongo(?:db)?\b",
    "Redis": r"\bredis\b",
    "Prisma": r"\bprisma\b",
    "SQL": r"\bsql\b",
    "GraphQL": r"\bgraphql\b",
    "REST APIs": r"\brest(?:ful)?\s*(?:apis?|services)\b|\brestful\b",
    "WebSockets": r"\bweb\s?sockets?\b|\bsocket\.?io\b",
    "Docker": r"\bdocker\b",
    "Kubernetes": r"\bkubernetes\b|\bk8s\b",
    "AWS": r"\baws\b|amazon web services",
    "GCP": r"\bgcp\b|google cloud",
    "Azure": r"\bazure\b",
    "Linux": r"\blinux\b",
    "CI/CD": r"\bci\s?/\s?cd\b|github actions|jenkins",
    "Git": r"\bgit\b|\bgithub\b",
    "Tailwind": r"\btailwind\b",
    "HTML/CSS": r"\bhtml5?\b|\bcss3?\b",
    "Microservices": r"\bmicro-?services?\b",
    "Kafka": r"\bkafka\b",
    "Java": r"\bjava\b(?!\s*script)",
    "Spring Boot": r"\bspring\s?boot\b",
    "Go": r"\bgolang\b|\bgo\s+(?:lang|developer|engineer)\b",
    "Ruby/Rails": r"\bruby\b|\brails\b",
    "PHP": r"\bphp\b|\blaravel\b",
    ".NET/C#": r"\.net\b|\bc#",
    "C++": r"c\+\+",
    "Rust": r"\brust\b",
    "Kotlin": r"\bkotlin\b",
    "Flutter": r"\bflutter\b",
    "Swift": r"\bswift(?:ui)?\b",
    "iOS": r"\bios\b",
    "Android": r"\bandroid\b",
    "Scala": r"\bscala\b",
    "Elixir": r"\belixir\b",
    "Svelte": r"\bsvelte(?:kit)?\b",
    "Terraform": r"\bterraform\b",
    "Elasticsearch": r"\belastic\s?search\b",
    "RabbitMQ": r"\brabbit\s?mq\b",
    "Spark": r"\b(?:apache\s)?spark\b",
    "Machine Learning": r"\bmachine learning\b|\bml engineer",
    "PyTorch/TensorFlow": r"\bpytorch\b|\btensorflow\b",
    "Pandas": r"\bpandas\b",
    "Snowflake": r"\bsnowflake\b",
    "DynamoDB": r"\bdynamo\s?db\b",
    # ---- data, design, business and general skills (so any kind of resume gets matched)
    "Excel": r"\b(?:ms |microsoft )?excel\b",
    "Power BI": r"\bpower\s?bi\b",
    "Tableau": r"\btableau\b",
    "Looker": r"\blooker\b",
    "Google Analytics": r"\bgoogle analytics\b|\bga4\b",
    "Data Analysis": r"\bdata analy(?:sis|tics)\b",
    "Statistics": r"\bstatistic(?:s|al)\b",
    "R": r"(?<![\w-])R(?![\w-])(?=[\s,/)])",
    "Figma": r"\bfigma\b",
    "Adobe Photoshop": r"\bphotoshop\b",
    "Adobe Illustrator": r"\billustrator\b",
    "UX Research": r"\bux research\b|\buser research\b|\busability testing\b",
    "Wireframing": r"\bwirefram(?:e|es|ing)\b|\bprototyp(?:e|es|ing)\b",
    "AutoCAD": r"\bautocad\b",
    "SEO": r"\bseo\b|search engine optimi[sz]ation",
    "Content Writing": r"\bcontent writ(?:ing|er)\b|\bcopywrit(?:ing|er)\b",
    "Social Media": r"\bsocial media\b",
    "Digital Marketing": r"\bdigital marketing\b|\bperformance marketing\b",
    "Google Ads": r"\bgoogle ads\b|\badwords\b|\bppc\b",
    "Salesforce": r"\bsalesforce\b",
    "HubSpot": r"\bhubspot\b",
    "CRM": r"\bcrm\b",
    "SAP": r"\bsap\b",
    "Tally": r"\btally\b",
    "QuickBooks": r"\bquickbooks\b",
    "Accounting": r"\baccounting\b|\bbookkeeping\b",
    "Financial Modeling": r"\bfinancial model(?:l)?ing\b",
    "Budgeting": r"\bbudget(?:ing|s)?\b",
    "Auditing": r"\baudit(?:ing|s)?\b",
    "Taxation": r"\btax(?:ation|es)?\b|\bgst\b|\bvat\b",
    "Project Management": r"\bproject management\b|\bpmp\b",
    "Product Management": r"\bproduct management\b|\broadmap(?:s|ping)?\b",
    "Agile/Scrum": r"\bagile\b|\bscrum\b|\bkanban\b",
    "Jira": r"\bjira\b",
    "Stakeholder Management": r"\bstakeholder(?:s| management)?\b",
    "Business Analysis": r"\bbusiness analy(?:sis|st)\b|\brequirements gathering\b",
    "Sales": r"\bsales\b|\bbusiness development\b|\blead generation\b",
    "Negotiation": r"\bnegotiat(?:ion|ing|e)\b",
    "Customer Service": r"\bcustomer (?:service|support|success)\b",
    "Recruitment": r"\brecruit(?:ment|ing)\b|\btalent acquisition\b|\bsourcing\b",
    "HR": r"\bhuman resources\b|\bhrms\b|\bpayroll\b|\bonboarding\b",
    "Operations": r"\boperations\b|\blogistics\b|\bsupply chain\b",
    "Inventory": r"\binventory\b|\bwarehous(?:e|ing)\b",
    "Teaching": r"\bteaching\b|\bcurriculum\b|\blesson plan",
    "Patient Care": r"\bpatient care\b|\bclinical\b",
    "Communication": r"\bcommunication skills\b|\bwritten and verbal\b",
    "Leadership": r"\bleadership\b|\bteam management\b|\bpeople management\b",
    "Microsoft Office": r"\bms office\b|\bmicrosoft office\b|\bpowerpoint\b|\bword\b(?= ,|,| and excel)",
}
_SKILL_RE = {k: re.compile(v, re.I) for k, v in SKILL_PATTERNS.items()}
# languages / frameworks that define what a job is ("Java Developer", "iOS Engineer")
STACKS = {"Node.js", "Python", "Java", "Spring Boot", "Go", "Ruby/Rails", "PHP", ".NET/C#", "C++", "Rust",
          "Kotlin", "Swift", "iOS", "Android", "Flutter", "React Native", "Angular", "Vue", "React", "Django",
          "Scala", "Elixir", "TypeScript", "JavaScript"}


def detect_skills(text: str) -> list[str]:
    return [k for k, rx in _SKILL_RE.items() if rx.search(text or "")]


def match_score(profile: dict, title: str, skills: list[str], my_skills: set[str], title_skills=None) -> int:
    """0-100: how well a job fits one resume profile (see profiles.build_profile)."""
    title_l = (title or "").lower()
    skills_set = set(skills)
    title_skills = set(detect_skills(title)) if title_skills is None else title_skills
    primary = set(profile["primary_skills"])
    primary_in_title = bool(title_skills & primary)
    primary_in_desc = bool(skills_set & primary)
    title_hit = any(re.search(h, title_l, re.I) for h in profile["title_hints"])
    # jobs that name fewer than 3 skills get less credit: the description is too vague to be sure
    coverage = len(skills_set & my_skills) / max(len(skills_set), 3)
    # title is the strongest signal; a skill only mentioned in the description counts less
    score = (25 if primary_in_title else 0) + (15 if primary_in_desc else 0) + 15 * title_hit + 45 * coverage
    # title names a main stack (e.g. "Java Developer") that this resume doesn't have
    stacks = title_skills & STACKS
    if stacks and not (stacks & (profile["skills"] | primary)):
        score = min(score, 30)
    return int(round(min(score, 100)))


# ---------------------------------------------------------------- misc
def parse_date(value) -> str | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            v = float(value)
            if v > 1e12:  # ms
                v /= 1000
            return datetime.fromtimestamp(v, tz=timezone.utc).isoformat(timespec="seconds")
        s = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OSError, OverflowError):
        return None


def norm_words(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"\b(sr|senior)\b\.?", "senior", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def make_ids(source: str, source_id: str, title: str, company: str, city_or_mode: str):
    jid = hashlib.sha1(f"{source}|{source_id}".encode()).hexdigest()[:16]
    dedup = hashlib.sha1(
        f"{company_key(company)}|{norm_words(title)}|{(city_or_mode or '').lower()}".encode()
    ).hexdigest()[:20]
    return jid, dedup

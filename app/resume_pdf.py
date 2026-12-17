"""Builds a one-page resume PDF tailored to a job, in the same layout as your
original resumes (Roboto, centered name, small-caps section headings with a
rule, bold role / right-aligned dates, italic company / location).

Tailoring for a job:
- finds the job's major skills (title first, then how often the description names them);
- the Technical Skills section then lists only those, in your own wording, grouped under
  your own categories, and the summary's "using A, B, and C" names them;
- projects and bullets are reordered so the relevant ones come first.
A skill the job wants that isn't on your resume is only added when you tick it yourself.
"""

import io
import re
from xml.sax.saxutils import escape

from reportlab.lib.colors import black
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from .config import FONTS_DIR
from .normalize import SKILL_PATTERNS, _SKILL_RE, detect_skills

_fonts_ready = False


def _register_fonts():
    global _fonts_ready
    if _fonts_ready:
        return
    for name in ("Roboto-Regular", "Roboto-Bold", "Roboto-Italic", "Roboto-BoldItalic"):
        pdfmetrics.registerFont(TTFont(name, str(FONTS_DIR / f"{name}.ttf")))
    pdfmetrics.registerFontFamily("Roboto-Regular", normal="Roboto-Regular", bold="Roboto-Bold",
                                  italic="Roboto-Italic", boldItalic="Roboto-BoldItalic")
    _fonts_ready = True


# ======================================================================= tailoring
def _norm(s):
    return re.sub(r"\.js\b|\(es6\+\)|[^a-z0-9+#/ ]", "", (s or "").lower()).strip()


class _Relevance:
    def __init__(self, job_title, job_text):
        self.text = _norm(f"{job_title}\n{job_text}")
        self.skills = set(detect_skills(f"{job_title}\n{job_text}"))
        self.title_skills = set(detect_skills(job_title))

    def __call__(self, item: str) -> int:
        s = set(detect_skills(item or ""))
        score = 2 * len(s & self.skills) + 3 * len(s & self.title_skills)
        n = _norm(item)
        if len(n) >= 3 and n in self.text:
            score += 1
        return score


def _stable_sort(items, key):
    return [x for _, x in sorted(enumerate(items), key=lambda p: (-key(p[1]), p[0]))]


_USING_LIST = re.compile(r"(using )((?:[^.]|\.(?=\S))+?), and ((?:[^.,]|\.(?=\S))+)(\.)(?=\s|$)")


def _join(items):
    return " and ".join(items) if len(items) == 2 else ", ".join(items[:-1]) + ", and " + items[-1]


def _tailor_summary(summary, rel):
    """'... using A, B, C, and D.' -> the same technologies, most relevant first."""
    m = _USING_LIST.search(summary)
    if not m:
        return summary
    items = [x.strip() for x in m.group(2).split(",")] + [m.group(3).strip()]
    items = _stable_sort(items, rel)
    listed = _join(items)
    return summary[: m.start()] + m.group(1) + listed + m.group(4) + summary[m.end():]


# ------------------------------------------------------------- job's major skills
MAJOR_LIMIT = 10
MIN_FOCUS = 4
FRONTEND = {"React", "Next.js", "Redux", "Angular", "Vue", "JavaScript", "TypeScript", "Tailwind", "HTML/CSS",
            "React Native", "Flutter"}
DEVOPS = {"Docker", "Kubernetes", "AWS", "GCP", "Azure", "Linux", "CI/CD"}
TOOLS = {"Git", "WebSockets", "Kafka"}


def job_major_skills(job: dict, limit: int = MAJOR_LIMIT) -> list[str]:
    """The job's main skills: named in the title, or mentioned most in the description."""
    title, desc = job.get("title", "") or "", job.get("description", "") or ""
    in_title = set(detect_skills(title))
    scored = []
    for i, (name, rx) in enumerate(_SKILL_RE.items()):
        n = len(rx.findall(desc)) + (6 if name in in_title else 0)
        if n:
            scored.append((-n, i, name))
    names = [n for *_, n in sorted(scored)]
    # "SQL" adds nothing next to a specific database
    if "SQL" in names and {"PostgreSQL", "MySQL"} & set(names):
        names.remove("SQL")
    return names[:limit]


def _skill_index(resume: dict) -> dict:
    """canonical skill -> [(variant, category, your wording)] across all your resume versions."""
    idx = {}
    for vk, v in resume.get("variants", {}).items():
        for cat, items in v.get("skills", []):
            for item in items:
                for sk in detect_skills(item):
                    idx.setdefault(sk, []).append((vk, cat, item))
    return idx


def resume_has(resume: dict) -> set[str]:
    """Every canonical skill that appears anywhere on your resumes (skills, summary, projects, experience)."""
    parts = []
    for v in resume.get("variants", {}).values():
        parts.append(v.get("summary", ""))
        parts += [i for _, items in v.get("skills", []) for i in items]
        for p in v.get("projects", []):
            parts += [p.get("stack", ""), *p.get("bullets", [])]
        for e in v.get("experience", []):
            parts += e.get("bullets", [])
    return set(detect_skills("\n".join(parts)))


def _category_for(skill: str, cats: list[str]) -> str:
    want = ("front",) if skill in FRONTEND else ("devops", "cloud", "deploy") if skill in DEVOPS else \
        ("tool", "real-time") if skill in TOOLS else ("back", "language", "core")
    for c in cats:
        if any(w in c.lower() for w in want):
            return c
    return cats[0] if cats else "Skills"


def _short(item: str, canonical: str) -> str:
    """Your wording for the summary line, unless it's long ('AWS S3 / DigitalOcean Spaces' -> 'AWS')."""
    return item if len(item) <= 16 and "(" not in item and "/" not in item else canonical


def _focused_skills(resume, base, job_text, focus):
    """Technical Skills with only the focus skills, in your wording and categories, in the job's order."""
    variants = resume.get("variants", {})
    b = variants.get(base) or next(iter(variants.values()), {})
    cats = [c for c, _ in b.get("skills", [])]
    order = {sk: i for i, sk in enumerate(focus)}
    rank = lambda item: min([order[k] for k in detect_skills(item) if k in order] or [len(order)])
    out = {c: [] for c in cats}
    covered, seen = set(), set()

    def add(cat, item):
        if _norm(item) in seen:
            return
        seen.add(_norm(item))
        out.setdefault(cat, []).append(item)
        covered.update(k for k in detect_skills(item) if k in order)

    # 1. your own items (this resume first, then your other one) that the job wants
    for v in [b] + [x for x in variants.values() if x is not b]:
        for cat, items in v.get("skills", []):
            for item in items:
                found = detect_skills(item)
                # items we can't classify (e.g. "Highcharts") count when the job names them as a whole word
                wanted = (found and all(k in order for k in found)) or (
                    not found and len(item) >= 4 and re.search(rf"\b{re.escape(item.lower())}\b", job_text))
                if wanted:
                    add(cat if cat in out else _category_for((detect_skills(item) or [""])[0], cats), item)
    # 2. focus skills you ticked that none of your items cover
    for sk in focus:
        if sk not in covered:
            add(_category_for(sk, cats), sk)
    return [(c, sorted(items, key=rank)) for c, items in out.items() if items]


def tailor(resume: dict, base: str, job: dict | None, focus: list[str] | None = None):
    """Content for one resume variant tailored to this job (or unchanged if no job).

    focus: the job's major skills to show. None = the job's major skills that are on your resume.
    """
    variants = resume.get("variants", {})
    b = variants.get(base) or next(iter(variants.values()), {})
    others = [v for k, v in variants.items() if k != base]
    rel = _Relevance(job.get("title", ""), job.get("description", "")) if job else (lambda _x: 0)

    summary = b.get("summary", "")
    if job and focus is None:
        have = resume_has(resume)
        focus = [k for k in job_major_skills(job) if k in have]
    focused = None
    # too few skills named (a vague description): keep everything, with the job's skills first
    if job and focus and len(focus) >= MIN_FOCUS:
        job_text = f"{job.get('title', '')}\n{job.get('description', '')}".lower()
        focused = _focused_skills(resume, base, job_text, focus)
        idx = _skill_index(resume)
        words = [_short(idx[k][0][2], k) if k in idx else k for k in focus[:5]]
        m = _USING_LIST.search(summary)
        if m and len(words) >= 2:
            listed = _join(words)
            summary = summary[: m.start()] + m.group(1) + listed + m.group(4) + summary[m.end():]
    elif job:
        summary = _tailor_summary(summary, rel)

    # skills: reorder within each category; borrow relevant items from another variant's same category
    skills = []
    for cat, items in b.get("skills", []):
        have = {_norm(i) for i in items}
        extra = []
        for o in others:
            for i in dict((c, it) for c, it in o.get("skills", [])).get(cat, []):
                if _norm(i) not in have and rel(i) > 0:
                    extra.append(i)
                    have.add(_norm(i))
        merged = list(items) + extra
        skills.append((cat, _stable_sort(merged, rel) if job else merged))
    if focused:
        skills = focused

    # projects: most relevant first; borrow a strongly relevant project from another variant
    def proj_rel(p):
        return rel(p.get("stack", "")) * 2 + sum(rel(x) for x in p.get("bullets", []))

    projects = [dict(p) for p in b.get("projects", [])]
    if job:
        names = {p.get("name") for p in projects}
        for o in others:
            for p in o.get("projects", []):
                if p.get("name") not in names and proj_rel(p) >= 4 and len(projects) < 4:
                    projects.append(dict(p))
                    names.add(p.get("name"))
        projects = _stable_sort(projects, proj_rel)
        for p in projects:
            p["bullets"] = _stable_sort(p.get("bullets", []), rel)

    # experience: roles stay chronological, bullets reordered
    experience = [dict(e) for e in b.get("experience", [])]
    if job:
        for e in experience:
            e["bullets"] = _stable_sort(e.get("bullets", []), rel)

    return {"header": resume.get("header", {}), "summary": summary, "skills": skills, "projects": projects,
            "experience": experience, "education": resume.get("education", []),
            "achievements": resume.get("achievements", [])}


# ======================================================================= rendering
PAGE_W, PAGE_H = letter
MARGIN_L, MARGIN_R = 36, 40
TOP, BOTTOM = 36, 30


class _Doc:
    def __init__(self, c, s):
        self.c, self.s, self.y = c, s, PAGE_H - TOP
        self.pages = 1
        self.w = PAGE_W - MARGIN_L - MARGIN_R
        self.body = ParagraphStyle("body", fontName="Roboto-Regular", fontSize=10.1 * s, leading=12.4 * s)
        self.skill = ParagraphStyle("skill", fontName="Roboto-Regular", fontSize=9.0 * s, leading=11.0 * s,
                                    leftIndent=11 * s)
        self.bullet = ParagraphStyle("bullet", fontName="Roboto-Regular", fontSize=9.0 * s, leading=11.0 * s,
                                     leftIndent=27 * s, bulletIndent=20 * s, bulletFontName="Roboto-Regular",
                                     bulletFontSize=9 * s)

    def ensure(self, h):
        """Start a new page if the next h points don't fit."""
        if self.y - h < BOTTOM:
            self.c.showPage()
            self.pages += 1
            self.y = PAGE_H - TOP

    def para(self, text, style, bullet=None):
        p = Paragraph(text, style, bulletText=bullet)
        _, h = p.wrap(self.w, 1000)
        self.ensure(h)
        p.drawOn(self.c, MARGIN_L, self.y - h)
        self.y -= h

    def heading(self, text):
        s, c = self.s, self.c
        self.ensure(9 * s + 14.2 * s + 6.5 * s + 30 * s)  # keep a heading with its first lines
        self.y -= 9 * s
        big, small = 14.2 * s, 11.2 * s
        x = MARGIN_L
        base = self.y - big
        for i, word in enumerate(text.split()):
            if i:
                x += pdfmetrics.stringWidth(" ", "Roboto-Bold", small)
            first, rest = word[0].upper(), word[1:].upper()
            c.setFont("Roboto-Bold", big)
            c.drawString(x, base, first)
            x += pdfmetrics.stringWidth(first, "Roboto-Bold", big)
            c.setFont("Roboto-Bold", small)
            c.drawString(x, base, rest)
            x += pdfmetrics.stringWidth(rest, "Roboto-Bold", small)
        c.setLineWidth(0.5)
        c.line(MARGIN_L, base - 3.2 * s, PAGE_W - MARGIN_R, base - 3.2 * s)
        self.y = base - 6.5 * s

    def row(self, left, right, font, size, right_font=None, left_indent=11):
        s, c = self.s, self.c
        self.ensure(size * 1.4)
        self.y -= size * 1.18
        c.setFont(font, size)
        c.drawString(MARGIN_L + left_indent * s, self.y, left)
        if right:
            c.setFont(right_font or font, size)
            c.drawRightString(PAGE_W - MARGIN_R, self.y, right)
        self.y -= size * 0.2


def _render(content, s) -> tuple[bytes, int]:
    H = content["header"]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle(f"{H.get('name', '')} - Resume")
    c.setAuthor(H.get("name", ""))
    c.setFillColor(black)
    d = _Doc(c, s)

    # name + contact
    name_size = 25.5 * s
    c.setFont("Roboto-Bold", name_size)
    d.y -= name_size * 0.78
    c.drawCentredString(PAGE_W / 2, d.y, H.get("name", ""))
    contact_size = 9.0 * s
    d.y -= contact_size * 1.45
    parts = [(H.get("phone"), None), (H.get("email"), f"mailto:{H.get('email')}"),
             (H.get("linkedin"), f"https://{H.get('linkedin')}"), (H.get("github"), f"https://{H.get('github')}")]
    parts = [(t, l) for t, l in parts if t]
    widths = [pdfmetrics.stringWidth(t, "Roboto-Regular", contact_size) for t, _ in parts]
    sep_w = pdfmetrics.stringWidth(" | ", "Roboto-Regular", contact_size)
    x = PAGE_W / 2 - (sum(widths) + sep_w * (len(parts) - 1)) / 2
    c.setFont("Roboto-Regular", contact_size)
    for i, ((text, link), w) in enumerate(zip(parts, widths)):
        if i:
            c.drawString(x, d.y, " | ")
            x += sep_w
        c.drawString(x, d.y, text)
        if link:
            c.linkURL(link, (x, d.y - 2, x + w, d.y + contact_size), relative=0)
        x += w

    if content["summary"]:
        d.heading("Summary")
        d.para(escape(content["summary"]), d.body)

    if content["skills"]:
        d.heading("Technical Skills")
        for cat, items in content["skills"]:
            d.para(f"<b>{escape(cat)}</b>: {escape(', '.join(items))}", d.skill)

    if content["projects"]:
        d.heading("Projects")
        for p in content["projects"]:
            d.row(p.get("name", ""), p.get("date", ""), "Roboto-Bold", 10.1 * s, "Roboto-Regular")
            if p.get("stack"):
                d.row(p["stack"], "", "Roboto-Italic", 9.6 * s)
            for b in p.get("bullets", []):
                d.para(escape(b), d.bullet, bullet="•")

    if content["experience"]:
        d.heading("Experience")
        for e in content["experience"]:
            d.row(e.get("title", ""), e.get("dates", ""), "Roboto-Bold", 10.1 * s, "Roboto-Regular")
            if e.get("company") or e.get("location"):
                d.row(e.get("company", ""), e.get("location", ""), "Roboto-Italic", 9.6 * s)
            for b in e.get("bullets", []):
                d.para(escape(b), d.bullet, bullet="•")

    if content["education"]:
        d.heading("Education")
        for ed in content["education"]:
            d.row(ed.get("school", ""), ed.get("location", ""), "Roboto-Bold", 10.1 * s, "Roboto-Regular")
            if ed.get("degree") or ed.get("dates"):
                d.row(ed.get("degree", ""), ed.get("dates", ""), "Roboto-Italic", 9.6 * s)

    if content["achievements"]:
        d.heading("Achievements")
        for a in content["achievements"]:
            d.para(escape(a), d.bullet, bullet="•")

    c.showPage()
    c.save()
    return buf.getvalue(), d.pages


def build_resume_pdf(resume: dict, base: str, job: dict | None = None, focus: list[str] | None = None) -> bytes:
    _register_fonts()
    content = tailor(resume, base, job, focus)
    # shrink slightly (down to 82%) to keep it on one page, like the original; otherwise allow more pages
    scale, best = 1.0, None
    while scale >= 0.82:
        pdf, pages = _render(content, scale)
        best = best or pdf
        if pages == 1:
            return pdf
        scale -= 0.02
    return best


def resume_filename(name: str, base: str = "", job: dict | None = None) -> str:
    """Simple download name, the same for every job: e.g. JaneDoe-Resume.pdf."""
    prefix = re.sub(r"[^A-Za-z0-9]+", "", name or "")[:40]
    return f"{prefix or 'My'}-Resume.pdf"

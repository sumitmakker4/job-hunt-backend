"""Best-effort resume PDF -> structured data (the same shape the resume editor uses).

Works well for single-column resumes with section headings (Summary, Skills,
Projects, Experience, Education, ...). The result is only a draft: the user
reviews and fixes it in the editor before it's used.
"""

import io
import re
import unicodedata

from pypdf import PdfReader

SECTION_PATTERNS = [
    ("summary", r"(professional\s+)?(summary|profile|objective|about( me)?|career objective)"),
    ("skills", r"(technical\s+|key\s+|core\s+)?(skills|technologies|tech stack|competencies)( & tools| and tools)?"),
    ("projects", r"(personal\s+|academic\s+|key\s+)?projects"),
    ("experience", r"(work\s+|professional\s+)?(experience|employment( history)?|work history)"),
    ("education", r"education|academics|qualifications"),
    ("achievements", r"achievements|awards|certifications?|accomplishments|honou?rs|achievements\s*&\s*certifications"),
]
_SECTION_RE = [(k, re.compile(rf"^\s*{p}\s*:?\s*$", re.I)) for k, p in SECTION_PATTERNS]
_BULLET = re.compile(r"^\s*(?:[•●▪◦‣➢►✓]\s*|[\-\*–]\s+)")  # "•x" ok; "-"/"*" need a space
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"(\+?\d[\d\s-]{8,}\d)")
_LINKEDIN = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w-]+/?", re.I)
_GITHUB = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w-]+/?", re.I)


def _section_of(line):
    s = line.strip()
    if not s or len(s) > 40:
        return None
    for key, rx in _SECTION_RE:
        if rx.match(s):
            return key
    return None


def _split_lr(line):
    """'Title      Date' -> ('Title', 'Date') using the big gap layout extraction keeps."""
    parts = re.split(r"\s{3,}", line.strip())
    if len(parts) >= 2:
        return parts[0].strip(), parts[-1].strip()
    return line.strip(), ""


def _indent(line):
    return len(line) - len(line.lstrip())


def extract_lines(pdf_bytes: bytes) -> list[str]:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    lines = []
    for page in reader.pages:
        try:
            text = page.extract_text(extraction_mode="layout")
        except Exception:
            text = page.extract_text()
        text = unicodedata.normalize("NFKC", text or "")
        lines += [l.rstrip() for l in text.splitlines()]
    return lines


def _entries(lines):
    """Group lines into entries: header lines (no bullet) followed by bullets."""
    body = [l for l in lines if l.strip()]
    if not body:
        return []
    base = min(_indent(l) for l in body)
    entries, cur = [], None
    for line in body:
        if _BULLET.match(line):
            if cur is None:
                cur = {"head": [], "bullets": []}
                entries.append(cur)
            cur["bullets"].append(_BULLET.sub("", line).strip())
            continue
        # wrapped continuation of a bullet: indented deeper than entry headers, no right-aligned part
        if cur and cur["bullets"] and _indent(line) > base + 1 and not _split_lr(line)[1]:
            cur["bullets"][-1] += " " + line.strip()
            continue
        if cur is None or cur["bullets"] or len(cur["head"]) >= 2:
            cur = {"head": [], "bullets": []}
            entries.append(cur)
        cur["head"].append(_split_lr(line))
    return entries


def _two(head):
    (a, ar) = head[0] if head else ("", "")
    (b, br) = head[1] if len(head) > 1 else ("", "")
    return a, ar, b, br


def parse_resume_pdf(pdf_bytes: bytes) -> dict:
    lines = extract_lines(pdf_bytes)
    sections, current = {"_header": []}, "_header"
    for line in lines:
        key = _section_of(line)
        if key:
            current = key
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)

    # header: name + contact details
    head = [l.strip() for l in sections.get("_header", []) if l.strip()]
    contact = " ".join(head[1:])
    header = {
        "name": head[0] if head else "",
        "email": (_EMAIL.search(contact) or [""])[0] if _EMAIL.search(contact) else "",
        "phone": _PHONE.search(contact).group(1).strip() if _PHONE.search(contact) else "",
        "linkedin": re.sub(r"^https?://(www\.)?", "", _LINKEDIN.search(contact).group(0)).rstrip("/") if _LINKEDIN.search(contact) else "",
        "github": re.sub(r"^https?://(www\.)?", "", _GITHUB.search(contact).group(0)).rstrip("/") if _GITHUB.search(contact) else "",
    }

    summary = " ".join(l.strip() for l in sections.get("summary", []) if l.strip())

    skills = []
    for line in sections.get("skills", []):
        s = _BULLET.sub("", line).strip()
        if not s:
            continue
        if ":" in s:
            cat, items = s.split(":", 1)
            skills.append([cat.strip(), [i.strip() for i in re.split(r",(?![^()]*\))", items) if i.strip()]])
        elif skills:
            skills[-1][1] += [i.strip() for i in s.split(",") if i.strip()]
        else:
            skills.append(["Skills", [i.strip() for i in s.split(",") if i.strip()]])

    projects = []
    for e in _entries(sections.get("projects", [])):
        a, ar, b, br = _two(e["head"])
        projects.append({"name": a, "date": ar or br, "stack": b, "bullets": e["bullets"]})

    experience = []
    for e in _entries(sections.get("experience", [])):
        a, ar, b, br = _two(e["head"])
        experience.append({"title": a, "dates": ar, "company": b, "location": br, "bullets": e["bullets"]})

    education = []
    for e in _entries(sections.get("education", [])):
        a, ar, b, br = _two(e["head"])
        education.append({"school": a, "location": ar, "degree": b, "dates": br})
        if e["bullets"] and education:
            education[-1]["degree"] = (education[-1]["degree"] + " " + "; ".join(e["bullets"])).strip()

    achievements = []
    for e in _entries(sections.get("achievements", [])):
        achievements += e["bullets"] or [" ".join(x[0] for x in e["head"])]

    return {
        "header": header,
        "variant": {"summary": summary, "skills": skills, "projects": projects, "experience": experience},
        "education": education,
        "achievements": [a for a in achievements if a],
        "found_sections": [k for k in sections if k != "_header"],
    }

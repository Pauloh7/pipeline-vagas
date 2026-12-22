"""Shape of the model's answer and the evidence check.

The schema fields were in English before the rest of the code: with
Portuguese field names, llama3.2 translated the skills ("linguagem inglesa",
"escrever"), seen on 16/12/2026. The evidence comes before the name so the
model copies the text first.

Every skill carries the passage of the description where it appears. A passage
that is not in the job text is treated as made up, and the skill is left out of
the result.
"""
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field

MAX_SKILLS = 25

Category = Literal["programming_language", "framework", "tool", "platform", "database", "methodology", "spoken_language", "other"]
Seniority = Literal["intern", "junior", "mid", "senior", "lead", "manager", "director", "not_stated"]
Education = Literal["not_required", "technical", "bachelor", "postgraduate", "not_stated"]


class Skill(BaseModel):
    evidence: str = Field(description="Exact words copied from the posting that mention the skill")
    skill: str = Field(description="The skill as written in the evidence, e.g. 'Python', 'SQL', 'Figma'")
    category: Category
    required: bool = Field(description="false only if the posting says preferred, nice to have, bonus or plus")


class Requirements(BaseModel):
    # No hard limit: the prompt asks for at most MAX_SKILLS, but the API does not
    # enforce maxItems, and on 16/12/2026 332 jobs came back with more than 25
    # items; rejecting the whole job for that lost everything.
    skills: list[Skill]
    seniority: Seniority
    years_evidence: str | None = Field(description="Exact words stating the years of experience, or null")
    min_years_experience: int | None = Field(description="Number of years from years_evidence, or null")
    education: Education


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = t.replace("’", "'").replace("–", "-").replace("—", "-")
    return " ".join(re.findall(r"\w+|[^\w\s]", t))


def evidence_in_text(evidence: str | None, text: str) -> bool:
    if not evidence or len(evidence.strip()) < 2:
        return False
    return _normalize(evidence) in _normalize(text)


# Suffixes the model adds that are not in the text ("Embedded Systems Experience").
_SUFFIXES = re.compile(r"\s+(experience|skills?|knowledge|proficiency|expertise|background|tools?)$", re.I)
# "&" only separates with spaces around it: "GD&T" is a single name.
_SEPARATORS = re.compile(r"\s*(?:,|;|/|\band\b|\bor\b)\s*|\s+&\s+", re.I)
# Not skills: they have their own field or are another kind of requirement.
# The driver's license shows up in several languages (permis B, permiso de conducir,
# carteira de motorista), so the pattern keeps those words.
_NOT_A_SKILL = re.compile(
    r"\b(degree|bachelor|master|mba|phd|diploma|ged|years?|licen[cs]e|licencia|background check|"
    r"driving record|attention to detail|problem[- ]solving|communication|teamwork|self[- ]?starter|"
    r"permis|permiso|f[uü]hrerschein|carteira de motorista|habilita[cç][aã]o)\b",
    re.I,
)


# Prefixes where the slash does not separate items: "pre/post deployment" is a single name.
_PREFIX_SLASH = re.compile(r"\b(pre|post|front|back|full|co|in|out|on|off|up|down|inbound|outbound)\s*/\s*(?=\w)", re.I)
_PROTECTED_SLASH = "∕"  # 'division slash', switched back after the split
# Acronyms that are a single name. Without this, on 16/12/2026 "A/B testing" became "A"
# (40 companies) and "CI/CD" became "CI" and "CD" (142 and 115 companies).
_ACRONYM_WITH_SLASH = re.compile(r"\b(CI/CD|CI/CT|A/B|UI/UX|UX/UI|TCP/IP|PL/SQL|I/O|AR/VR|VR/AR|B2B/B2C|FP&A)\b", re.I)


def name_parts(name: str) -> list[str]:
    """'Python, PyTorch and Hugging Face' -> ['Python', 'PyTorch', 'Hugging Face']."""
    n = name.replace("_", " ")
    n = _PREFIX_SLASH.sub(lambda m: m.group(1) + _PROTECTED_SLASH, n)
    n = _ACRONYM_WITH_SLASH.sub(lambda m: m.group(0).replace("/", _PROTECTED_SLASH), n)
    n = re.sub(r"\s*\((language|spoken language|programming language|or similar|etc\.?)\)\s*", " ", n, flags=re.I)
    n = re.sub(r",?\s*etc\.?$", "", n.strip(), flags=re.I)
    parts = []
    for p in _SEPARATORS.split(n):
        p = _SUFFIXES.sub("", p.strip(" .:-")).replace(_PROTECTED_SLASH, "/")
        if p and len(p) <= 60:
            parts.append(p)
    return parts


def validate(req: Requirements, text: str) -> dict:
    """Separates what has evidence in the text from what does not.

    Each part of the name is accepted only if it appears in the quoted passage
    and the passage is in the job text (acronyms of 1 or 2 letters, like 'R',
    'C', 'Go', must appear as a whole word in the passage).
    """
    accepted, rejected, seen = [], [], set()
    for s in req.skills:
        evidence_ok = evidence_in_text(s.evidence, text)
        for part in name_parts(s.skill):
            item = {"skill": part, "category": s.category, "required": s.required, "evidence": s.evidence}
            if _NOT_A_SKILL.search(part):
                rejected.append({**item, "reason": "not_a_skill"})
                continue
            np_, ne = _normalize(part), _normalize(s.evidence)
            in_evidence = re.search(rf"(?<!\w){re.escape(np_)}(?!\w)", ne) is not None
            if not (evidence_ok and in_evidence):
                rejected.append({**item, "reason": "no_evidence"})
            elif np_ not in seen:
                seen.add(np_)
                accepted.append(item)

    years = req.min_years_experience
    years_ok = None
    if years is not None:
        years_ok = evidence_in_text(req.years_evidence, text) and bool(re.search(rf"\b{years}\b", req.years_evidence or ""))
    return {
        "skills": accepted,
        "rejected_skills": rejected,
        "model_seniority": req.seniority,
        "min_years_experience": years if years_ok else None,
        "rejected_years_experience": years if years_ok is False else None,
        "education": req.education,
    }

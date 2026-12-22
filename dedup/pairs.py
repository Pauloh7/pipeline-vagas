"""Candidate pairs between Himalayas and the ATS (Ashby/Lever), with the similarity measures.

Blocking: only postings from the same company (company_slug) are compared.
There is no deduplication inside one ATS here: two postings on the same board
are different postings from the company, even with the same title (e.g. one
per country).
"""
import re
import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz

from .countries import to_iso2

# Decorations that Himalayas adds to the title and that do not exist in the ATS
# (seen at mercor on 16/12/2026: "HR Specialist - Fully Remote | Up to $65/hr").
_DECORATIONS = [
    r"\|\s*up\s*to\s*\$?[\d.,]+\s*k?\s*(/\s*(hr|hour|h|year|yr))?",
    r"\|\s*upto\s*\$?[\d.,]+\s*k?\s*(/\s*(hr|hour|h|year|yr))?",
    r"-\s*fully\s+remote\b",
    r"\(m\s*/\s*[wf]\s*/\s*d\)",
]
# Himalayas title cut short (seen at tsmg): a prefix only counts above a minimum length.
MIN_PREFIX_LENGTH = 40


def normalize_title(title: str | None) -> str:
    t = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
    for pattern in _DECORATIONS:
        t = re.sub(pattern, " ", t)
    return " ".join(re.findall(r"[a-z0-9]+", t))


# Modes that count as the same title. 'fuzzy' is informational only: the fuzzy
# score goes above 0.9 between "... with Chinese language" and "... with Danish
# language" (tsmg), where the differing word is exactly the one that tells the jobs apart.
SAME_TITLE_MODES = {"equal", "prefix", "contained"}
MAX_EXTRA_WORDS = 1
MIN_WORDS_CONTAINED = 3


def title_similarity(himalayas_title: str, ats_title: str) -> tuple[float, str]:
    """Returns (score 0-1, how it matched).

    equal: the normalized titles are equal. prefix: the Himalayas one is the start
    of the other (Himalayas cuts long titles). contained: the words of one are all
    in the other, which has at most MAX_EXTRA_WORDS more ("Staff Software
    Engineer" x "Senior/Staff Software Engineer", zoox).
    """
    h, a = normalize_title(himalayas_title), normalize_title(ats_title)
    if not h or not a:
        return 0.0, "empty"
    if h == a:
        return 1.0, "equal"
    if len(h) >= MIN_PREFIX_LENGTH and a.startswith(h):
        return 1.0, "prefix"
    th, ta = h.split(), a.split()
    shorter, longer = (th, ta) if len(th) <= len(ta) else (ta, th)
    if (
        len(set(shorter)) >= MIN_WORDS_CONTAINED
        and set(shorter) <= set(longer)
        and len(longer) - len(shorter) <= MAX_EXTRA_WORDS
    ):
        return round(len(shorter) / len(longer), 4), "contained"
    return fuzz.token_sort_ratio(h, a) / 100, "fuzzy"


def shingles(text: str | None, k: int = 5) -> frozenset:
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    return frozenset(" ".join(tokens[i : i + k]) for i in range(max(len(tokens) - k + 1, 0)))


def jaccard(a: frozenset, b: frozenset) -> float | None:
    """None when one side has no text: no description is not 'different'."""
    if not a or not b:
        return None
    return len(a & b) / len(a | b)


MIN_OVERLAP_SHINGLES = 10


def overlap(a: frozenset, b: frozenset) -> float | None:
    """|A∩B| / min(|A|,|B|): the shorter text is contained in the longer one.

    For Himalayas x ATS, where one side sometimes adds or cuts passages (tsmg
    "Junior Recruiter with French": the 28 Lever shingles are inside the 32 of
    Himalayas; Jaccard 0.875). None if a side has no text or the shorter one
    has fewer than MIN_OVERLAP_SHINGLES shingles.
    """
    if not a or not b or min(len(a), len(b)) < MIN_OVERLAP_SHINGLES:
        return None
    return len(a & b) / min(len(a), len(b))


def himalayas_countries(location_text: str | None) -> frozenset:
    return frozenset(c for c in (to_iso2(x) for x in (location_text or "").split(";")) if c)


def ats_country(country_text: str | None) -> str | None:
    return to_iso2(country_text)


def country_compatibility(himalayas_countries: frozenset, ats_country: str | None) -> str:
    if not himalayas_countries or not ats_country:
        return "unknown"
    return "compatible" if ats_country in himalayas_countries else "conflict"


@dataclass(frozen=True)
class Posting:
    posting_key: str
    source: str
    company_slug: str
    title: str
    location_text: str | None
    country_text: str | None
    description: frozenset


def load(con) -> list[Posting]:
    rows = con.sql(
        """
        select posting_key, source, company_slug, title, location_text, country_text, description_text
        from main.int_posting
        where company_slug in (select company_slug from main.dim_company where len(sources) > 1)
        order by posting_key
        """
    ).fetchall()
    return [Posting(k, s, c, t, loc, ctry, shingles(d)) for k, s, c, t, loc, ctry, d in rows]


def candidate_pairs(postings: list[Posting], min_title_score: float = 0.6):
    """Every (Himalayas, ATS) pair from the same company with a somewhat similar title."""
    by_company: dict[str, dict[str, list[Posting]]] = {}
    for p in postings:
        side = "h" if p.source == "himalayas" else "ats"
        by_company.setdefault(p.company_slug, {"h": [], "ats": []})[side].append(p)

    for company, groups in sorted(by_company.items()):
        for h in groups["h"]:
            hc = himalayas_countries(h.location_text)
            for a in groups["ats"]:
                score, mode = title_similarity(h.title, a.title)
                if score < min_title_score:
                    continue
                ac = ats_country(a.country_text)
                yield {
                    "company_slug": company,
                    "himalayas_key": h.posting_key,
                    "ats_key": a.posting_key,
                    "ats_source": a.source,
                    "himalayas_title": h.title,
                    "ats_title": a.title,
                    "himalayas_location": h.location_text,
                    "ats_location": a.location_text,
                    "title_score": round(score, 4),
                    "title_mode": mode,
                    "himalayas_countries": ",".join(sorted(hc)),
                    "ats_country": ac,
                    "country": country_compatibility(hc, ac),
                    "description_score": None if (j := jaccard(h.description, a.description)) is None else round(j, 4),
                }

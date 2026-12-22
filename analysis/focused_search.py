"""Scraping/crawling jobs searched directly on Himalayas, with no LLM and no cost.

Usage: python -m analysis.focused_search profile/profile.json data/analysis/focused_himalayas.json

The collected data (boards of 18 companies + the Himalayas feed) has almost no
data acquisition jobs: on 16/12/2026, none of the 39 that ask for scraping had
scraping in the title. Here the search uses the q parameter of the Himalayas
search API and keeps the jobs whose title is in the field. Skills in common =
profile skills that show up as whole words in the job text (no model extraction).
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TERMS = [
    "web scraping", "scraping", "web crawling", "crawler", "data acquisition engineer", "data extraction engineer",
    "reverse engineer anti-bot",
]
# also matches the Portuguese "aquisição de dados" (data acquisition)
FIELD_TITLE = re.compile(
    r"scrap|crawl|data acquisition|aquisi[cç][aã]o de dados|web data|data extraction|anti.?bot|bot (detection|mitigation)", re.I
)
REVERSE_ENGINEERING = re.compile(r"reverse engineer", re.I)
"""A title that only counts when the job text is about scraping: on its own, it is also malware or hardware work."""
FIELD_TEXT = re.compile(r"scrap|crawl|anti.?bot|bot detection|web data", re.I)
URL = "https://himalayas.app/jobs/api/search?"


def _get(params: dict) -> dict:
    req = urllib.request.Request(URL + urllib.parse.urlencode(params), headers={"User-Agent": "pipeline-vagas/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def search() -> tuple[dict, dict]:
    jobs, totals = {}, {}
    for term in TERMS:
        page, read = 1, 0
        while True:
            d = _get({"q": term, "page": page})
            if "jobs" not in d or "totalCount" not in d:
                raise RuntimeError(f"unexpected response for {term!r}: {str(d)[:200]}")
            for j in d["jobs"]:
                jobs.setdefault(j["guid"], j)
            read += len(d["jobs"])
            if not d["jobs"] or read >= d["totalCount"] or page >= 15:
                break
            page += 1
            time.sleep(1)
        totals[term] = {"total": d["totalCount"], "read": read}
    return jobs, totals


def _text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).lower()


def in_common(skills: list[str], text: str) -> list[str]:
    found = []
    for s in skills:
        if re.search(rf"(?<![\w]){re.escape(s.lower())}(?![\w])", text):
            found.append(s)
    return found


def main(profile_path: str, output: str) -> dict:
    profile = json.loads(Path(profile_path).read_text(encoding="utf-8"))
    jobs, totals = search()
    languages = {"English", "Portuguese"}
    rows = []
    for j in jobs.values():
        text = _text(j.get("description"))
        reverse = REVERSE_ENGINEERING.search(j["title"]) and FIELD_TEXT.search(text)
        if not (FIELD_TITLE.search(j["title"]) or reverse):
            continue
        countries = j.get("locationRestrictions") or []
        rows.append({
            "title": j["title"], "company": j["companyName"], "url": j["applicationLink"].split("?")[0],
            "countries": countries, "accepts_brazil": "Brazil" in countries or not countries,
            "seniority": j.get("seniority") or [], "type": j.get("employmentType"),
            "published": datetime.fromtimestamp(j["pubDate"], timezone.utc).date().isoformat() if j.get("pubDate") else None,
            "salary": None if j.get("minSalary") is None and j.get("maxSalary") is None else
                      {"min": j.get("minSalary"), "max": j.get("maxSalary"), "currency": j.get("currency"), "period": j.get("salaryPeriod")},
            "in_common": [s for s in in_common(profile["skills"], text) if s not in languages],
        })
    rows.sort(key=lambda r: (not r["accepts_brazil"], -len(r["in_common"])))
    data = {"searched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "terms": totals,
            "distinct_jobs": len(jobs), "jobs": rows}
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return {"distinct_jobs": len(jobs), "in_field": len(rows), "accept_brazil": sum(r["accepts_brazil"] for r in rows)}


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], sys.argv[2]), ensure_ascii=False))

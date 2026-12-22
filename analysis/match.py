"""Matches the profile (profile/profile.json, outside git) with the extracted jobs. No cost: DuckDB only.

Usage: python -m analysis.match data/jobs.duckdb profile/profile.json data/analysis/match.json

Job score (0 to 1) = weight of the job's skills that the profile has / (weight of
all the job's skills + SMOOTHING); "coverage" is the same ratio without the
smoothing. Spoken languages are left out of the sum (they only show up as missing).
Weight = rarity among companies, log(C / companies that ask for it), times 1 if
required and 0.5 if preferred. "English" (398 companies) weighs little;
"curl_cffi" weighs a lot.

Profile x job matching: same normalized spelling and the same synonyms as dbt
(skill_alias seed), or the profile skill showing up as whole words inside the
job's one ("Python" matches "Python scripting"; "SQL" does not match "NoSQL").

Location eligibility:
- brazil: Himalayas lists Brazil among the countries, or the job is in Brazil;
- remote_country_not_stated: remote with no known country;
- outside: a known country other than Brazil.
"""
import csv
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
BRAZIL = {"BR", "Brazil", "Brasil"}
# Smoothing: the score is weight_held / (total_weight + SMOOTHING). Without it, a job
# with 3 generic skills, 2 of them in the profile, ranked above data engineering
# jobs with 12 in common (seen on 16/12/2026).
SMOOTHING = 8.0
# Spoken languages do not count in favor: almost every job asks for one, and they say
# nothing about whether the job is in the field.
# The main list only has jobs with at least this many skills in common.
MIN_IN_COMMON = 3
# Skills of the current resume focus (data acquisition), for the separate section.
FOCUS = {"webscraping", "scraping", "crawling", "crawlers", "datascraping", "webcrawling", "selenium",
         "beautifulsoup", "scrapy", "playwright", "puppeteer", "dataacquisition", "dataextraction"}
# normalized spellings, including the Portuguese ones that show up in the data
LANGUAGES = {"english", "portuguese", "spanish", "german", "french", "ingles", "portugues"}


def spelling(name: str) -> str:
    t = unicodedata.normalize("NFKD", (name or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9+#]", "", t)


def words(name: str) -> list[str]:
    t = unicodedata.normalize("NFKD", (name or "").lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9+#]+", t)


def load_aliases() -> dict[str, str]:
    with open(ROOT / "warehouse" / "seeds" / "skill_alias.csv", encoding="utf-8") as f:
        return {r["spelling"]: spelling(r["canonical"]) for r in csv.DictReader(f)}


class Profile:
    def __init__(self, names: list[str], aliases: dict[str, str]):
        self.keys = {aliases.get(spelling(n), spelling(n)) for n in names}
        self.seqs = [words(n) for n in names if words(n)]

    def has(self, text_key: str, name: str) -> bool:
        if text_key in self.keys:
            return True
        w = words(name)
        return any(w[i : i + len(s)] == s for s in self.seqs for i in range(len(w) - len(s) + 1))


def location_eligibility(source: str, country: str | None, locations: list | None, workplace: str) -> str:
    if source == "himalayas":
        listed = [x.strip() for loc in (locations or []) for x in (loc or "").split(";")]
        if any(x in BRAZIL for x in listed):
            return "brazil"
        return "remote_country_not_stated" if not any(listed) else "outside"
    if country in BRAZIL:
        return "brazil"
    if not country and workplace == "remote":
        return "remote_country_not_stated"
    return "outside"


def main(db: str, profile_path: str, output: str) -> dict:
    profile_json = json.loads(Path(profile_path).read_text(encoding="utf-8"))
    aliases = load_aliases()
    profile = Profile(profile_json["skills"], aliases)
    project = Profile(profile_json.get("project_skills", []), aliases)
    accepted = set(profile_json["accepted_seniorities"])
    max_years = profile_json["years_experience"]

    con = duckdb.connect(db, read_only=True)
    total_companies = con.sql("select count(distinct company_key) from main.fct_job").fetchall()[0][0]
    skill_weight = {k: math.log(total_companies / max(1, c)) for k, c in
                    con.sql("select normalized_name, company_count from main.dim_skill").fetchall()}
    jobs = con.sql(
        """
        select j.job_key, j.title, coalesce(c.company_name, c.company_slug) as company, j.representative_source,
               j.sources, j.country_text, j.locations, j.workplace, j.employment_type, j.salary_min, j.salary_max,
               j.currency, j.salary_period, j.representative_url, j.first_published_at, r.seniority,
               r.min_years_experience
        from main.fct_job j
        join main.dim_company c using (company_key)
        join main.fct_job_requirement r using (job_key)
        where r.status = 'ok'
        """
    ).fetchall()
    skills = defaultdict(list)
    for k, text_key, name, required in con.sql(
        "select job_key, text_key, coalesce(canonical_name, original_name), required from main.brg_job_skill"
    ).fetchall():
        skills[k].append((text_key, name, required))
    con.close()

    result = []
    for (k, title, company, source, sources, country, locations, workplace, emp_type, smin, smax, currency, period,
         url, published, seniority, years) in jobs:
        items = skills.get(k, [])
        if len(items) < 3:
            continue
        has, missing_required, missing_preferred, missing_project = [], [], [], []
        total = held = 0.0
        for text_key, name, required in items:
            w = skill_weight.get(text_key, math.log(total_companies)) * (1.0 if required else 0.5)
            total += w
            if text_key in LANGUAGES:
                if not profile.has(text_key, name):
                    (missing_required if required else missing_preferred).append(name)
                continue
            if profile.has(text_key, name):
                has.append(name)
                held += w
            else:
                (missing_required if required else missing_preferred).append(name)
                if project.has(text_key, name):
                    missing_project.append(name)
        location = location_eligibility(source, country, locations, workplace)
        focus = any(c in FOCUS for c, _, _ in items)
        result.append({
            "id": k, "title": title, "company": company, "sources": sources, "url": url,
            "location": location, "country": country, "locations": (locations or [])[:3], "workplace": workplace,
            "employment_type": emp_type,
            "salary": None if smin is None and smax is None else {"min": smin, "max": smax, "currency": currency, "period": period},
            "published": published.date().isoformat() if published else None,
            "seniority": seniority, "seniority_ok": seniority in accepted,
            "min_years": years, "years_ok": years is None or years <= max_years,
            "score": round(held / (total + SMOOTHING), 3) if total else 0.0,
            "coverage": round(held / total, 3) if total else 0.0,
            "scraping_focus": focus,
            "has": has, "missing_required": missing_required, "missing_preferred": missing_preferred,
            "missing_covered_by_project": missing_project,
        })

    result.sort(key=lambda r: -r["score"])
    eligible_all = [r for r in result if r["location"] != "outside" and r["seniority_ok"] and r["years_ok"]]
    eligible = [r for r in eligible_all if len(r["has"]) >= MIN_IN_COMMON]

    # gaps: required skills missing in the 300 eligible jobs with the highest score
    top = eligible[:300]
    gap_jobs, gap_companies = Counter(), defaultdict(set)
    for r in top:
        for n in set(r["missing_required"]):
            gap_jobs[n] += 1
            gap_companies[n].add(r["company"])
    gaps = [{"skill": n, "jobs": c, "companies": len(gap_companies[n]),
             "covered_by_project": project.has(spelling(n), n)}
            for n, c in sorted(gap_jobs.items(), key=lambda kv: (-len(gap_companies[kv[0]]), -kv[1]))[:40]]

    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "profile": {"title": profile_json["title"], "years": max_years, "search": profile_json["search"],
                    "skills": profile_json["skills"], "project_skills": profile_json.get("project_skills", [])},
        "totals": {"jobs_with_requirements": len(jobs), "scored": len(result),
                   "eligible_location_seniority_years": len(eligible_all), "eligible": len(eligible),
                   "min_in_common": MIN_IN_COMMON,
                   "by_location": dict(Counter(r["location"] for r in result))},
        "jobs": eligible[:800],
        # jobs that ask for scraping/crawling, in any location and seniority (the data has few)
        "scraping_jobs": [r for r in result if r["scraping_focus"]],
        "gaps": gaps,
    }
    out.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data["totals"]


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:4]), ensure_ascii=False))

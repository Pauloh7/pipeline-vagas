"""Jobs from Brazilian companies, from companies in the scraping field, and from open job boards. No cost.

Usage: python -m analysis.broad_search data/jobs.duckdb profile/profile.json data/analysis/broad_search.json

Greenhouse: public job board API, boards-api.greenhouse.io/v1/boards/{company}/jobs.
GitHub: open issues of the job repositories (one issue = one job), through the GitHub API.
Hacker News and We Work Remotely: see open_boards.py.
Gupy is left out: its terms of use (version of 01/07/2026) forbid "agregar, copiar ou
duplicar partes do Gupy Recrutamento e Seleção, incluindo oportunidades de trabalho expiradas"
(aggregating, copying or duplicating parts of the service, including expired job openings).

No model extraction: profile skills are searched as whole words in the text.
Score = sum of the weights of the skills in common (rarity among companies, from dim_skill);
it is for ranking and is not comparable with the extraction score.
"""
import html
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import duckdb

from .focused_search import in_common
from .match import load_aliases, spelling
from .open_boards import freehire, hacker_news, jobgether, oxylabs, reach, we_work_remotely

UA = {"User-Agent": "pipeline-vagas/0.1 (personal project)", "Accept": "application/json"}

# Checked on 16/12/2026: all of them answered with jobs (count on that day).
GREENHOUSE = {
    "arco": "Arco Educação", "btgpactual": "BTG Pactual", "stone": "Stone", "c6bank": "C6 Bank",
    "xpinc": "XP Inc.", "quintoandar": "QuintoAndar", "inter": "Inter", "gympass": "Wellhub (Gympass)",
    "ebanx": "EBANX", "vtex": "VTEX", "jusbrasil": "Jusbrasil", "wildlifestudios": "Wildlife Studios",
    "blip": "Blip", "rdstation": "RD Station", "mobiauto": "Mobiauto",
    "zenrows": "ZenRows", "fingerprint": "Fingerprint",
    "tavily": "Tavily", "yipitdata": "YipitData", "similarweb": "Similarweb", "zoominfo": "ZoomInfo",
}
# Brazilian or Latin American companies that use other ATSs (checked by the job locations on 16/12/2026).
ASHBY = {"nubank": "Nubank", "belvo": "Belvo", "apify": "Apify", "exa": "Exa", "firecrawl": "Firecrawl", "HUMAN": "HUMAN Security",
         "perplexity": "Perplexity", "seon": "SEON", "SearchApi": "SearchApi"}
LEVER = {"kavak": "Kavak"}
# Found through the links on each company's careers page (16/12/2026). SmartRecruiters: jobs in Brazil
# only, and the detail (with the description) only for jobs with a title in the field, to make few calls.
SMARTRECRUITERS = {"Experian": "Serasa Experian"}
WORKABLE = {"bigdatacorp": "BigDataCorp", "zyte": "Zyte", "joom": "Joom"}
# Companies that sell scraping, proxies or web search (not Brazilian): ZenRows (Greenhouse), Apify, Exa and
# Firecrawl (Ashby), Zyte (Workable). Checked on 21/12/2026, all with open jobs and none in Brazil; they are
# here to flag when they open a remote job that accepts the country. Anti-bot companies (21/12/2026): Fingerprint
# (Greenhouse; its job texts say it hires remotely "from almost any country") and HUMAN Security (Ashby).
# Companies with data collection teams (22/12/2026): Tavily, YipitData, Similarweb and ZoomInfo (Greenhouse),
# Perplexity and SEON (Ashby). All with jobs in the field and none open to Brazil on that day.
# SearchApi (Ashby, 22/12/2026): scraping, anti-bot and proxy jobs, remote in dozens of countries including Brazil.
# Left out: Neoway uses Gupy (its terms forbid aggregating); Semantix uses InHire, which has no documented
# public API. Escavador, Digesto, Idwall, Infosimples, Webmotors, Turivius, Datarisk, Unico and
# ClearSale: the HTML of their careers pages did not show the platform (or blocked access).
# Repositories with activity in 2026; issues older than WINDOW_DAYS are left out.
GITHUB = ["backend-br/vagas", "soujava/vagas-java", "frontendbr/vagas", "CocoaHeadsBrasil/vagas", "datascience-br/vagas"]
WINDOW_DAYS = 120
# Titles in the field, in English and in Portuguese (dados, engenheiro, desenvolvedor, automação, plataforma, integração).
FIELD = re.compile(r"dados|data\b|python|back.?end|engenheir|engineer|develop|desenvolv|scrap|crawl|automa|software|etl|"
                   r"reverse engineer|anti.?bot|bot detection|"
                   r"analytics|plataforma|platform|devops|sre|cloud|integra", re.I)

ASKS_SCRAPING = re.compile(r"web.?scrap|\bscraping\b|\bscrapers?\b|\bcrawl(ing|ers?)\b|\bscrapy\b", re.I)

SCRAPING_ROLE = re.compile(r"scrap|crawl|anti.?bot|captcha|bot (detection|mitigation)|web (data|access)", re.I)
SCRAPING_ROLE_IF_TEXT = re.compile(r"reverse engineer|proxy|proxies|data (acquisition|extraction|collection)|browser", re.I)
"""Titles that are also used in other fields: they only count when the text asks for scraping."""
MIN_MENTIONS = 2
"""Times an aggregator's text has to name scraping to count as part of the job: one is often a passing remark."""
NOT_HANDS_ON = re.compile(r"\b(manager|director|gerente|sales|ventas|vendas|partnerships?|gtm)\b", re.I)
OTHER_ROLE = re.compile(r"\bsales\b|account (executive|manager)|marketing|recruit|writer|content|support|product manager|advocate", re.I)


def is_scraping_role(title: str, text: str) -> bool:
    """Whether scraping is the job itself, judged by the title. The text alone is not enough: companies
    that live off web data mention it in every opening, whatever the role."""
    if OTHER_ROLE.search(title):
        return False
    return bool(SCRAPING_ROLE.search(title) or (SCRAPING_ROLE_IF_TEXT.search(title) and ASKS_SCRAPING.search(text)))


def names_scraping(job: dict) -> bool:
    """Whether scraping is in the text of a technical job whose title does not say it (MixRank: "Software Engineers").
    Jobgether is left out: its API has no description."""
    if job["source"] == "jobgether" or not FIELD.search(job["title"]) or OTHER_ROLE.search(job["title"]) or NOT_HANDS_ON.search(job["title"]) or is_scraping_role(job["title"], job["text"]):
        return False
    return len(ASKS_SCRAPING.findall(job["text"])) >= (MIN_MENTIONS if job["source"] == "freehire" else 1)


def _join_locations(first: str, others: list) -> str:
    """Every place the job accepts, not only the main one: SearchApi lists Lithuania first and Brazil among dozens of others."""
    return "; ".join(dict.fromkeys(x for x in [first, *others] if x))


def _short(location: str) -> str:
    """Location for display: the first place and how many more there are."""
    first, *rest = location.split("; ")
    return f"{first} (+{len(rest)} more)" if len(rest) > 2 else location


def without_repeats(jobs: list[dict], others: list[dict]) -> list[dict]:
    """Jobs of an aggregator that are not already in the other sources, by company and title."""
    def key(j: dict) -> tuple[str, str]:
        return tuple(re.sub(r"\W", "", j[k].lower()) for k in ("company", "title"))
    known = {key(j) for j in others}
    return [j for j in jobs if key(j) not in known]


def _get(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()


def greenhouse() -> tuple[list[dict], dict]:
    jobs, status = [], {}
    for token, name in GREENHOUSE.items():
        try:
            d = _get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
        except urllib.error.HTTPError as e:
            status[token] = f"HTTP error {e.code}"
            continue
        listing = d.get("jobs")
        if not isinstance(listing, list):
            status[token] = "error: response without a 'jobs' list"
            continue
        status[token] = len(listing)
        for j in listing:
            jobs.append({
                "source": "greenhouse", "company": name, "title": j.get("title", ""),
                "location": (j.get("location") or {}).get("name") or "", "url": j.get("absolute_url"),
                "date": (j.get("updated_at") or "")[:10], "text": _text(j.get("content")),
            })
        time.sleep(0.5)
    return jobs, status


def other_ats() -> tuple[list[dict], dict]:
    jobs, status = [], {}
    for token, name in ASHBY.items():
        try:
            listing = _get(f"https://api.ashbyhq.com/posting-api/job-board/{token}")["jobs"]
        except (urllib.error.HTTPError, KeyError) as e:
            status[token] = f"error: {e}"
            continue
        status[token] = len(listing)
        for j in listing:
            jobs.append({"source": "ashby", "company": name, "title": j.get("title", ""),
                         "location": _join_locations(j.get("location"), [x.get("location") for x in j.get("secondaryLocations") or []]),
                         "url": j.get("jobUrl"), "date": (j.get("publishedAt") or "")[:10],
                         "text": _text(j.get("descriptionHtml") or j.get("descriptionPlain"))})
    for token, name in LEVER.items():
        try:
            listing = _get(f"https://api.lever.co/v0/postings/{token}?mode=json")
        except urllib.error.HTTPError as e:
            status[token] = f"HTTP error {e.code}"
            continue
        status[token] = len(listing)
        for j in listing:
            text = (j.get("description") or "") + " " + " ".join((x.get("content") or "") for x in j.get("lists") or [])
            jobs.append({"source": "lever", "company": name, "title": j.get("text", ""),
                         "location": _join_locations((j.get("categories") or {}).get("location"), (j.get("categories") or {}).get("allLocations") or []),
                         "url": j.get("hostedUrl"),
                         "date": datetime.fromtimestamp(j["createdAt"] / 1000, timezone.utc).date().isoformat() if j.get("createdAt") else "",
                         "text": _text(text)})
    for token, name in SMARTRECRUITERS.items():
        listing, offset = [], 0
        try:
            while True:
                d = _get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings?country=br&limit=100&offset={offset}")
                listing += d.get("content", [])
                offset += 100
                if offset >= d.get("totalFound", 0) or not d.get("content"):
                    break
            if len(listing) != d.get("totalFound"):
                status[token] = f"error: read {len(listing)} of {d.get('totalFound')}"
        except urllib.error.HTTPError as e:
            status[token] = f"HTTP error {e.code}"
            continue
        status.setdefault(token, len(listing))
        for p in listing:
            text, url = "", f"https://jobs.smartrecruiters.com/{token}/{p['id']}"
            if FIELD.search(p.get("name", "")):
                try:
                    det = _get(p["ref"])
                    sections = (det.get("jobAd") or {}).get("sections", {})
                    text = " ".join(_text((sections.get(k) or {}).get("text")) for k in ("jobDescription", "qualifications"))
                    url = det.get("postingUrl") or url
                    time.sleep(0.2)
                except urllib.error.HTTPError:
                    pass
            loc = p.get("location") or {}
            jobs.append({"source": "smartrecruiters", "company": name, "title": p.get("name", ""),
                         "location": ", ".join(x for x in [loc.get("city"), "remote" if loc.get("remote") else "", "hybrid" if loc.get("hybrid") else ""] if x),
                         "url": url, "date": (p.get("releasedDate") or "")[:10], "text": text})
    for token, name in WORKABLE.items():
        try:
            listing = _get(f"https://apply.workable.com/api/v1/widget/accounts/{token}?details=true").get("jobs", [])
        except urllib.error.HTTPError as e:
            status[token] = f"HTTP error {e.code}"
            continue
        status[token] = len(listing)
        for j in listing:
            jobs.append({"source": "workable", "company": name, "title": j.get("title", ""),
                         "location": ", ".join(x for x in [j.get("city"), j.get("country"), "remote" if j.get("telecommuting") else ""] if x),
                         "url": j.get("url"), "date": j.get("published_on") or "", "text": _text(j.get("description"))})
    return jobs, status


def github() -> tuple[list[dict], dict]:
    jobs, status = [], {}
    cutoff = datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)
    for repo in GITHUB:
        read, page = 0, 1
        while True:
            try:
                d = _get(f"https://api.github.com/repos/{repo}/issues?state=open&sort=created&direction=desc&per_page=100&page={page}")
            except urllib.error.HTTPError as e:
                status[repo] = f"HTTP error {e.code}"
                break
            if not isinstance(d, list):
                status[repo] = "error: response is not a list"
                break
            new = [i for i in d if "pull_request" not in i and i["created_at"] >= cutoff.isoformat()[:19]]
            for i in new:
                labels = [x["name"] for x in i.get("labels", [])]
                jobs.append({
                    "source": "github", "company": repo, "title": i["title"],
                    "location": ", ".join(labels), "url": i["html_url"], "date": i["created_at"][:10],
                    "text": _text(i.get("body")) + " " + i["title"],
                })
            read += len(new)
            # sorted by creation: once a page has an old issue, the following ones do too
            if len(d) < 100 or len(new) < len([i for i in d if "pull_request" not in i]):
                break
            page += 1
            time.sleep(0.5)
        status.setdefault(repo, read)
    return jobs, status


def main(db: str, profile_path: str, output: str) -> dict:
    profile = json.loads(Path(profile_path).read_text(encoding="utf-8"))
    aliases = load_aliases()
    con = duckdb.connect(db, read_only=True)
    total_companies = con.sql("select count(distinct company_key) from main.fct_job").fetchall()[0][0]
    companies_by_skill = dict(con.sql("select normalized_name, company_count from main.dim_skill").fetchall())
    con.close()

    def weight(s: str) -> float:
        g = aliases.get(spelling(s), spelling(s))
        return math.log(total_companies / max(1, companies_by_skill.get(g, 1)))

    # Spoken languages do not count in favor (as in match.py). Profile words that are also
    # common English ("feature requests", "monitoring") give false positives when searched in the text.
    ignored = {"English", "Portuguese", "Requests", "monitoring", "mentoring", "code review", "proxies", "documentation"}
    gh_jobs, gh_status = greenhouse()
    other_jobs, other_status = other_ats()
    gh_status.update(other_status)
    git_jobs, git_status = github()
    hn_jobs, hn_status = hacker_news()
    wwr_jobs, wwr_status = we_work_remotely()
    jg_jobs, jg_status = jobgether()
    oxy_jobs, oxy_status = oxylabs()
    fh_jobs, fh_status = freehire()
    gh_status.update(oxy_status)
    collected = gh_jobs + other_jobs + oxy_jobs + git_jobs + hn_jobs + wwr_jobs
    # the scraping terms also bring jobs with nothing of the field: only the ones that show up in the radar stay.
    # Before Jobgether, because freehire has the description of the jobs it took from there
    collected += [j for j in without_repeats(fh_jobs, collected) if is_scraping_role(j["title"], j["text"]) or names_scraping(j)]
    collected += without_repeats(jg_jobs, collected)
    jobs = []
    for j in collected:
        common = [s for s in in_common(profile["skills"], j["text"].lower()) if s not in ignored]
        jobs.append({**{k: j[k] for k in ("source", "company", "title", "url", "date")}, "location": _short(j["location"]),
                     "in_field": bool(FIELD.search(j["title"])), "in_common": common,
                     "scraping_role": is_scraping_role(j["title"], j["text"]),
                     "asks_scraping": bool(ASKS_SCRAPING.search(j["title"] + " " + j["text"])),
                     "names_scraping": names_scraping(j),
                     # company boards and GitHub name cities, so only an explicit "Brazil" or "worldwide" is kept
                     "reach": j.get("reach") or (r if (r := reach(j["location"])) in ("brazil", "worldwide") else "not_stated"),
                     "score": round(sum(weight(s) for s in common), 1)})
    jobs.sort(key=lambda r: -r["score"])
    data = {"searched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "status": {"greenhouse": gh_status, "github": git_status, "hackernews": hn_status, "weworkremotely": wwr_status, "jobgether": jg_status, "freehire": fh_status},
            "github_window_days": WINDOW_DAYS, "jobs": jobs}
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Path(output).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return {**data["status"], "jobs": len(jobs), "in_field": sum(r["in_field"] for r in jobs),
            "scraping_roles": sum(r["scraping_role"] for r in jobs),
            "ask_scraping": sum(r["asks_scraping"] for r in jobs)}


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:4]), ensure_ascii=False, indent=1))

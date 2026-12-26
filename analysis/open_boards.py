"""International job boards read by broad_search: Hacker News, We Work Remotely, Jobgether, freehire and Oxylabs. No cost.

Hacker News: the monthly "Ask HN: Who is hiring?" thread, through the public Algolia API
(hn.algolia.com/api). One top-level comment = one company; the first line follows a loose
convention, "Company | Role | Location | REMOTE (Country)".
We Work Remotely: the public RSS feeds of the programming categories. On 22/12/2026 its terms
of use had no clause against automated reading, and the site offers the feeds.
Jobgether: its public search API for job assistants (jobgether.com/astroapi/ai/jobs/docs), no key. It has no
job description, and the job pages refuse scripts, so each result has to be read at the company's own site.
freehire: its public API (freehire.me/docs/api.md), without a key for personal use, with the full description.
Postings it took from Gupy are left out, for the same reason as in broad_search.
Oxylabs: its own careers site, through the sitemap; robots.txt allowed every page on 22/12/2026.
"""
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import pycountry

from dedup.countries import ALIASES

UA = {"User-Agent": "pipeline-vagas/0.1 (personal project)"}
HN_API = "https://hn.algolia.com/api/v1/"
HN_THREADS = 5
"""Monthly threads read, newest first (about the same window as the GitHub issues). The older the post,
the likelier the job is filled: the page shows the date."""
WWR_FEEDS = [
    "remote-programming-jobs", "remote-back-end-programming-jobs", "remote-full-stack-programming-jobs",
    "remote-devops-sysadmin-jobs", "all-other-remote-jobs",
]
MAX_FIELD = 70
JOBGETHER_API = "https://jobgether.com/astroapi/ai/jobs.json?"
JOBGETHER_TERMS = ["web scraping", "scraping", "crawler", "web crawling", "data acquisition", "data extraction", "anti-bot", "reverse engineer"]
JOBGETHER_DAYS = 90
"""Maximum the API accepts. Without it, jobs from seven months before still showed up."""
FREEHIRE_API = "https://freehire.me/api/v1/agent/jobs/search?"
FREEHIRE_QUERIES = [
    "title:scraping OR title:scraper OR title:crawler OR title:crawlers OR title:crawling",
    'title:"anti bot" OR title:antibot OR title:captcha OR title:"bot detection" OR title:"web data"',
    'title:"reverse engineer" OR title:"data acquisition" OR title:"data extraction" OR title:"data collection"',
    '"web scraping"', '"web crawling"', "scrapy crawler", "anti-bot scraping",
]
FREEHIRE_PAGES = 5
FREEHIRE_EXCLUDE = ["gupy"]
FREEHIRE_MAX_AGE = 730
"""Days. Old postings can still be open (Scrapfly's, of 2025, was on 25/12/2026), but the search also brought one of 2021."""
OXYLABS_SITEMAP = "https://career.oxylabs.io/sitemap.xml"
NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError)
NOT_A_JOB = re.compile(r"applications? closed|no longer accepting|position (is )?filled|^\W*closed\b|^\W*seeking work", re.I)

BRAZIL = re.compile(r"\b(brazil|brasil|bras[ií]lia|s[aã]o paulo|latam|latin america|south america)\b", re.I)
AMERICAS = re.compile(r"\b[Aa]mericas\b|\bAMER\b")
_WORLD = r"(?:world(?:[- ]?wide)?|global(?:ly)?|anywhere(?: in the world)?|any (?:country|location))"
WORLDWIDE = re.compile(rf"\b{_WORLD}\b(?! in\b)", re.I)
"""'Anywhere in the US' is not worldwide."""
REMOTE_WORLDWIDE = re.compile(rf"\bremote\W{{0,4}}{_WORLD}\b(?! in\b)", re.I)
REMOTE = re.compile(r"\bremote(ly)?\b", re.I)
NOT_REMOTE = re.compile(r"\b(not|no) remote\b", re.I)
_REGIONS = ["europe", "european", "north america", "asia", "africa", "middle east", "australia", "scandinavia", "nordics"]
_NAMES = sorted({c.name.lower() for c in pycountry.countries} | {a for a in ALIASES if len(a) > 3} | set(_REGIONS), key=len, reverse=True)
COUNTRY_NAME = re.compile(r"\b(" + "|".join(re.escape(n) for n in _NAMES) + r")\b", re.I)
COUNTRY_CODE = re.compile(r"\bU\.S\.|\b(USA?|UK|EU|EEA|EMEA|APAC|UAE|CET|CEST|EST|PST|PT|ET)\b(?!\$)")
"""Case-sensitive on purpose: 'us' is also a pronoun."""


def reach(text: str) -> str:
    """Whether someone in Brazil can apply, from a location line.

    Returns:
        "brazil": names Brazil or Latin America;
        "worldwide": says remote worldwide;
        "check": remote, with no country stated, limited to the Americas, or with both a country and "worldwide";
        "outside": on site, or remote limited to other countries or time zones.
    """
    if NOT_REMOTE.search(text):
        return "outside"
    if BRAZIL.search(text):
        return "brazil"
    if REMOTE_WORLDWIDE.search(text):
        return "worldwide"
    restricted = COUNTRY_NAME.search(text) or COUNTRY_CODE.search(text)
    if WORLDWIDE.search(text):
        return "check" if restricted else "worldwide"
    if REMOTE.search(text) and (AMERICAS.search(text) or not restricted):
        return "check"
    return "outside"


def _read(url: str) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _plain(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def parse_hn_post(post: dict) -> dict | None:
    """One top-level comment of the thread as a job, or None when it is not an open job
    (deleted, closed, someone looking for work, or without the "|" that separates the fields)."""
    raw = post.get("text") or ""
    header = _plain(re.split(r"<p>|\n", raw, maxsplit=1)[0])
    text = _plain(raw)
    if "|" not in header or NOT_A_JOB.search(text[:200]):
        return None
    header = re.sub(r"https?://\S+", "", header)[:300]
    company, *fields = [x.strip(" *") for x in header.split("|")]
    # without a line break after the header, its last field runs into the description
    # (it leaves the title, but still counts for the location: a long field may be the "Remote (countries)" one)
    fields = [f for f in fields if f]
    if not company or not fields:
        return None
    title = [f for f in fields if len(f) <= MAX_FIELD] or fields
    return {
        "source": "hackernews", "company": company[:80], "title": " | ".join(title)[:160],
        "location": " | ".join(f for f in fields if REMOTE.search(f))[:120],
        "reach": reach(" | ".join(fields)),
        "url": f"https://news.ycombinator.com/item?id={post['id']}", "date": post["created_at"][:10], "text": text,
    }


def hacker_news() -> tuple[list[dict], dict]:
    """Jobs of the latest HN_THREADS threads. A company that posts every month keeps only its newest post."""
    jobs, status = {}, {}
    try:
        hits = json.loads(_read(HN_API + "search_by_date?tags=story,author_whoishiring&hitsPerPage=20"))["hits"]
    except (*NETWORK_ERRORS, KeyError, ValueError) as e:
        return [], {"Hacker News": f"error: {e}"}
    threads = [h for h in hits if "who is hiring" in h["title"].lower()][:HN_THREADS]
    if not threads:
        return [], {"Hacker News": "error: no 'Who is hiring?' thread found"}
    for thread in threads:
        name = thread["title"].removeprefix("Ask HN: ")
        try:
            posts = json.loads(_read(HN_API + f"items/{thread['objectID']}"))["children"]
        except (*NETWORK_ERRORS, KeyError, ValueError) as e:
            status[name] = f"error: {e}"
            continue
        parsed = [j for j in map(parse_hn_post, posts) if j]
        status[name] = len(parsed) if parsed else f"error: none of {len(posts)} posts was read as a job"
        for j in parsed:
            key = re.sub(r"\(.*?\)|\W", "", j["company"].lower()) or j["url"]
            jobs.setdefault(key, j)
    return list(jobs.values()), status


def parse_wwr_feed(xml: bytes) -> list[dict]:
    """Items of one We Work Remotely feed. The title comes as "Company: Role"."""
    jobs = []
    for item in ET.fromstring(xml).iter("item"):
        company, _, title = item.findtext("title", "").partition(":")
        region = item.findtext("region", "").strip()
        published = item.findtext("pubDate")
        scope = reach(f"Remote {region}")
        if scope == "worldwide":
            # Not reliable: on 22/12/2026 jobs limited to the US and Canada in the text (Mercury) had this region.
            # Only the title can settle it: "(Brazil)" opens the job, "(Remote USA)" closes it.
            scope = reach(f"Remote | {title}")
            scope = "check" if scope == "worldwide" else scope
        jobs.append({
            "source": "weworkremotely", "company": company.strip(), "title": title.strip() or company.strip(),
            "location": region, "reach": scope, "url": item.findtext("link", "").split("?")[0],
            "date": parsedate_to_datetime(published).astimezone(timezone.utc).date().isoformat() if published else "",
            "text": _plain(item.findtext("description")) + " " + item.findtext("skills", ""),
        })
    return jobs


def we_work_remotely() -> tuple[list[dict], dict]:
    """Jobs of the programming feeds; one that shows up in two categories counts once."""
    jobs, status = {}, {}
    for feed in WWR_FEEDS:
        try:
            parsed = parse_wwr_feed(_read(f"https://weworkremotely.com/categories/{feed}.rss"))
        except (*NETWORK_ERRORS, ET.ParseError, ValueError) as e:
            status[feed] = f"error: {e}"
            continue
        new = [j for j in parsed if j["url"] not in jobs]
        jobs.update((j["url"], j) for j in new)
        status[feed] = len(new) if parsed else "error: feed without items"
        time.sleep(0.5)
    return list(jobs.values()), status


def parse_jobgether_job(job: dict, terms: list[str]) -> dict:
    """One result of the Jobgether search. With no description, the text is the search terms that found the job."""
    places = [x.strip() for x in (job.get("location") or "").split(",") if x.strip()]
    scope = reach("Remote | " + " | ".join(places))
    return {
        "source": "jobgether", "company": job["company"].strip(), "title": job["title"].strip(), "location": "; ".join(places),
        # "Anywhere" is not reliable: on 22/12/2026 it was on a Softgic job that other boards limit to Mexico
        "reach": "check" if scope == "worldwide" else scope,
        "url": job["url"], "date": (job.get("postedAt") or "")[:10], "text": "Found by: " + ", ".join(terms),
    }


def jobgether() -> tuple[list[dict], dict]:
    """Jobs that accept Brazil found by the scraping terms; one found by several terms counts once."""
    found, failed = {}, []
    for term in JOBGETHER_TERMS:
        page, more = 1, True
        while more and page <= 10:  # the API stops at page 10
            query = {"keyword": term, "locations": "brazil", "postedWithin": JOBGETHER_DAYS, "limit": 25, "page": page}
            try:
                d = json.loads(_read(JOBGETHER_API + urllib.parse.urlencode(query)))
                for j in d["jobs"]:
                    found.setdefault(j["id"], (j, []))[1].append(term)
                more = d["pagination"]["hasMore"]
            except (*NETWORK_ERRORS, KeyError, ValueError) as e:
                failed.append(f"{term}: {e}")
                break
            page += 1
            time.sleep(0.5)
    jobs = [parse_jobgether_job(j, terms) for j, terms in found.values()]
    return jobs, {"Jobgether": f"error: {'; '.join(failed)}" if failed else len(jobs)}


def freehire_reach(job: dict) -> str:
    """Same answers as reach(), from the country and region codes of the API.

    "global" with no country is only "check": on 25/12/2026 it was on a Hypersonix job that other boards limit to
    India. Several countries with some in Latin America is "check" too: Scrapfly hires by time zone and listed
    Argentina and Colombia, but not Brazil."""
    countries, regions = job.get("countries") or [], job.get("regions") or []
    if "br" in countries:
        return "brazil"
    if not countries:
        return "brazil" if "latam" in regions else "check" if "global" in regions else "outside"
    return "check" if len(countries) > 1 and "latam" in regions else "outside"


def parse_freehire_job(job: dict) -> dict:
    """One result of the freehire search. The link is the job page: the API's apply_url is closed to scripts in robots.txt."""
    return {
        "source": "freehire", "company": job["company"].strip(), "title": job["title"].strip(), "location": job.get("location") or "",
        "reach": freehire_reach(job), "url": f"https://freehire.me/jobs/{job['public_slug']}",
        "date": (job.get("posted_at") or "")[:10], "text": _plain(job.get("description")),
    }


def freehire() -> tuple[list[dict], dict]:
    """Remote jobs found by the scraping queries that may accept Brazil; one found by several queries counts once."""
    found, failed = {}, []
    for q in FREEHIRE_QUERIES:
        for page in range(FREEHIRE_PAGES):
            query = {"q": q, "countries": "br", "regions": ["latam", "global"], "work_mode": "remote", "source_exclude": FREEHIRE_EXCLUDE,
                     "description_format": "text", "limit": 100, "offset": page * 100}
            try:
                d = json.loads(_read(FREEHIRE_API + urllib.parse.urlencode(query, doseq=True)))
                meta = d["meta"]
                # the API answers a filter it does not know with the whole catalogue, and only says so here
                if ignored := [k for k in ("ignored_params", "ignored_values") if meta.get(k)]:
                    raise ValueError(f"filter ignored: {[meta[k] for k in ignored]}")
                for j in d["data"]:
                    found[j["public_slug"]] = parse_freehire_job(j)
                last = (page + 1) * 100 >= meta["total"]
            except (*NETWORK_ERRORS, KeyError, ValueError) as e:
                failed.append(f"{q[:30]}: {e}")
                break
            if last:
                break
        else:
            failed.append(f"{q[:30]}: read {FREEHIRE_PAGES * 100} of {meta['total']}")
    oldest = (datetime.now(timezone.utc) - timedelta(days=FREEHIRE_MAX_AGE)).date().isoformat()
    jobs = [j for j in found.values() if j["reach"] != "outside" and (not j["date"] or j["date"] >= oldest)]
    return jobs, {"freehire": f"error: {'; '.join(failed)}" if failed else len(jobs)}


def parse_oxylabs_page(url: str, page: str) -> dict:
    """One job page of the Oxylabs careers site. Under the title come the contract type (not always), the city and the company.

    Raises:
        ValueError: the page does not have that layout.
    """
    m = re.search(r"<h1[^>]*>(.*?)</h1>(.*)", page, re.S)
    facts = [_plain(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", m[2], re.S)[:3]] if m else []
    i = facts.index("Oxylabs") if "Oxylabs" in facts else 0
    if not i or not facts[i - 1] or len(facts[i - 1]) > MAX_FIELD:
        raise ValueError(f"unknown layout: {url}")
    return {"source": "oxylabs", "company": "Oxylabs", "title": _plain(m[1]), "location": facts[i - 1], "url": url, "date": "",
            "text": _plain(re.sub(r"<(script|style)\b.*?</\1>", " ", m[2], flags=re.S))}


def oxylabs() -> tuple[list[dict], dict]:
    """Open jobs on the Oxylabs careers site. The pages do not state when each job was posted."""
    try:
        urls = re.findall(r"<loc>(https://career\.oxylabs\.io/job/[^<]+)</loc>", _read(OXYLABS_SITEMAP).decode())
    except NETWORK_ERRORS as e:
        return [], {"Oxylabs": f"error: {e}"}
    jobs, failed = [], 0
    for url in dict.fromkeys(urls):
        try:
            jobs.append(parse_oxylabs_page(url, _read(url).decode()))
        except (*NETWORK_ERRORS, ValueError):
            failed += 1
        time.sleep(0.3)
    if failed or not jobs:
        return jobs, {"Oxylabs": f"error: read {len(jobs)} of {len(jobs) + failed}"}
    return jobs, {"Oxylabs": len(jobs)}

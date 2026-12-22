"""International job boards read by broad_search: Hacker News and We Work Remotely. No cost.

Hacker News: the monthly "Ask HN: Who is hiring?" thread, through the public Algolia API
(hn.algolia.com/api). One top-level comment = one company; the first line follows a loose
convention, "Company | Role | Location | REMOTE (Country)".
We Work Remotely: the public RSS feeds of the programming categories. On 22/12/2026 its terms
of use had no clause against automated reading, and the site offers the feeds.
"""
import html
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timezone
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
NETWORK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError)
NOT_A_JOB = re.compile(r"applications? closed|no longer accepting|position (is )?filled|^\W*closed\b|^\W*seeking work", re.I)

BRAZIL = re.compile(r"\b(brazil|brasil|latam|latin america|south america)\b", re.I)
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
    fields = [f for f in fields if f]
    if not company or not fields:
        return None
    return {
        "source": "hackernews", "company": company[:80], "title": " | ".join(fields)[:160],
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

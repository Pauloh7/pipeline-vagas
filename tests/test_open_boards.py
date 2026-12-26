"""Header lines and feed items taken from the real sources on 22/12/2026."""
import json

import pytest

from analysis.broad_search import _join_locations, _short, is_scraping_role, names_scraping, without_repeats
from analysis import open_boards
from analysis.open_boards import freehire, freehire_reach, parse_freehire_job, parse_hn_post, parse_jobgether_job, parse_oxylabs_page, parse_wwr_feed, reach


@pytest.mark.parametrize("text, expected", [
    ("Engineering Manager | REMOTE (Canada) and REMOTE (Brazil) | Full-time", "brazil"),
    ("Agentic QA Engineer | REMOTE (worldwide) | Contract, hourly", "worldwide"),
    ("Software Engineers | 100% Remote (Global) | Full-Time", "worldwide"),
    ("Security, Machine Learning | REMOTE(World) / Brno, Czech Republic | Equity", "worldwide"),
    ("Austin, TX | REMOTE(Worldwide) or ONSITE | Full Time", "worldwide"),
    ("Software & Web Scraping Engineers | Remote | Full-Time", "check"),
    ("AI Product Engineer | REMOTE (Americas & Europe) | Full-Time", "check"),
    ("AI Engineer | REMOTE (AMER or EMEA time zones)", "check"),
    ("Founding engineer | REMOTE (US; East Coast time preferred)", "outside"),
    ("Remote USA + Canada", "outside"),
    ("Data Infrastructure Engineer | REMOTE (US/EU)", "outside"),
    ("Product Engineer | London, UK | ONSITE (in person, not remote)", "outside"),
    ("Remote, anywhere in the US", "outside"),
    ("Senior SRE | NYC/SF ONSITE | Full-time", "outside"),
    ("Join us | Remote | $120k USD", "check"),
])
def test_reach(text, expected):
    assert reach(text) == expected


def _post(text):
    return {"id": 1, "text": text, "created_at": "2026-12-01T16:02:00.000Z"}


def test_hn_post_splits_company_from_role():
    j = parse_hn_post(_post("Kadoa | Software &amp; Web Scraping Engineers | Remote | Full-Time | <a href=\"https:&#x2F;&#x2F;kadoa.com\">https:&#x2F;&#x2F;kadoa.com</a><p>We build scrapers."))
    assert j["company"] == "Kadoa"
    assert j["title"] == "Software & Web Scraping Engineers | Remote | Full-Time"
    assert (j["location"], j["reach"]) == ("Remote", "check")
    assert "We build scrapers." in j["text"]


@pytest.mark.parametrize("text", [
    None,
    "I might just be adding to the enshittification, but people just don't care anymore",
    "APPLICATIONS CLOSED Stradem | Full-Stack Engineer | REMOTE",
    "SEEKING WORK | Remote (CET / UTC+1) | Async-first",
    "CLOSED: we are no longer accepting applications for this role. Desana | Interns",
])
def test_hn_comment_that_is_not_an_open_job(text):
    assert parse_hn_post(_post(text)) is None


FEED = """<?xml version="1.0"?><rss><channel>
<item><title>Pinterest: Staff Software Engineer, Edge</title><region>Anywhere in the World</region><skills>Python</skills>
<description>&lt;p&gt;Stop scraping&lt;/p&gt;</description><link>https://weworkremotely.com/remote-jobs/a?utm_source=rss</link>
<pubDate>Sat, 12 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Acme: Engineer (Remote USA)</title><region>Anywhere in the World</region><description/>
<link>https://weworkremotely.com/remote-jobs/b</link><pubDate>Sat, 12 Dec 2026 10:00:00 +0000</pubDate></item>
<item><title>Sezzle: Senior Software Engineer (Brazil)</title><region>Anywhere in the World</region><description/>
<link>https://weworkremotely.com/remote-jobs/c</link><pubDate>Sat, 12 Dec 2026 10:00:00 +0000</pubDate></item>
</channel></rss>"""


def test_wwr_item():
    a, b, c = parse_wwr_feed(FEED.encode())
    assert (a["company"], a["title"], a["reach"], a["date"]) == ("Pinterest", "Staff Software Engineer, Edge", "check", "2026-12-12")
    assert a["url"] == "https://weworkremotely.com/remote-jobs/a"
    assert a["text"] == "Stop scraping Python"
    assert b["reach"] == "outside"
    assert c["reach"] == "brazil"


@pytest.mark.parametrize("title, text, expected", [
    ("Experienced Web Scraping Engineer (Remote)", "", True),
    ("Anti-Bot Engineer", "", True),
    ("Crawler Jr", "", True),
    ("Reverse Engineer", "obfuscated scripts that stop scraping", True),
    ("Reverse Engineer", "malware analysis", False),
    ("Senior Software Engineer (Brazil)", "we do web scraping", False),
    ("Support Engineer (Web Scraping & Proxies)", "scraping", False),
    ("Sales Manager, Web Data", "scraping", False),
])
def test_scraping_role_is_judged_by_the_title(title, text, expected):
    assert is_scraping_role(title, text) is expected


def test_every_accepted_location_counts():
    places = _join_locations("Remote - Lithuania", ["Remote - Canada", "Remote - Brazil", "Remote", "Remote - Canada", None])
    assert reach(places) == "brazil"
    assert _short(places) == "Remote - Lithuania (+3 more)"
    assert _short("Berlin") == "Berlin"


def test_hn_header_without_line_break_drops_the_description():
    j = parse_hn_post(_post("Acme | Scraping Engineer | Remote | We build " + "a very long description " * 5))
    assert j["title"] == "Scraping Engineer | Remote"


def test_hn_long_location_still_counts():
    j = parse_hn_post(_post("Acme | Scraping Engineer | Remote from " + "Portugal, Spain, Chile, " * 4 + "Brazil"))
    assert (j["title"], j["reach"]) == ("Scraping Engineer", "brazil")


OXYLABS_PAGE = """<h1 class="x">Experienced Web Scraping Engineer (Remote)</h1><div><p>Full Time</p><p>Brasilia</p>
<p>Oxylabs</p></div><div><p>Unblock websites.</p><script>var x = "<p>no</p>";</script></div>"""


def test_oxylabs_page():
    j = parse_oxylabs_page("https://career.oxylabs.io/job/1/a/", OXYLABS_PAGE)
    assert (j["title"], j["location"]) == ("Experienced Web Scraping Engineer (Remote)", "Brasilia")
    assert parse_oxylabs_page("u", OXYLABS_PAGE.replace("<p>Full Time</p>", ""))["location"] == "Brasilia"
    assert reach(j["location"]) == "brazil"
    assert "Unblock websites." in j["text"] and "var x" not in j["text"]


@pytest.mark.parametrize("page", [
    "<p>no title</p>",
    "<h1>Engineer</h1><p>Full Time</p>",
    "<h1>Engineer</h1><p>Full Time</p><p>" + "description " * 10 + "</p><p>Oxylabs</p>",
])
def test_oxylabs_page_with_unknown_layout_is_an_error(page):
    with pytest.raises(ValueError):
        parse_oxylabs_page("u", page)


def _jobgether(location, title="Reverse Engineer", terms=("scraping",)):
    return parse_jobgether_job({"id": "1", "title": title, "company": "SearchApi ", "url": "https://jobgether.com/offer/1",
                                "location": location, "postedAt": "2026-12-06T10:00:00.000Z"}, list(terms))


@pytest.mark.parametrize("location, expected", [
    ("South America, Latin America, Brazil", "brazil"),
    ("Anywhere", "check"),
    ("United States, California (USA)", "outside"),
    (None, "check"),
])
def test_jobgether_reach(location, expected):
    assert _jobgether(location)["reach"] == expected


def test_jobgether_ambiguous_title_needs_a_scraping_term():
    found, other = _jobgether("Brazil"), _jobgether("Brazil", terms=("reverse engineer",))
    assert (found["company"], found["date"]) == ("SearchApi", "2026-12-06")
    assert is_scraping_role(found["title"], found["text"])
    assert not is_scraping_role(other["title"], other["text"])


def test_jobgether_job_already_on_the_company_board_is_dropped():
    board = [{"company": "SearchApi", "title": "Reverse engineer"}]
    new = _jobgether("Brazil", title="Crawler Engineer")
    assert without_repeats([_jobgether("Brazil"), new], board) == [new]


@pytest.mark.parametrize("countries, regions, expected", [
    (["ar", "br", "pl"], ["eu", "latam"], "brazil"),  # Oxylabs
    ([], ["latam"], "brazil"),
    ([], ["global"], "check"),  # Hypersonix, limited to India on other boards
    (["ar", "co", "es", "fr"], ["eu", "latam"], "check"),  # Scrapfly
    (["mx"], ["latam"], "outside"),
    (["us", "ca"], ["north_america"], "outside"),
    ([], [], "outside"),
    (None, None, "outside"),
])
def test_freehire_reach(countries, regions, expected):
    assert freehire_reach({"countries": countries, "regions": regions}) == expected


FREEHIRE_JOB = {"public_slug": "python-senior-engineer-scrapfly-x", "company": "Scrapfly", "title": "Python Senior Engineer", "location": None,
                "countries": ["ar", "co"], "regions": ["latam"], "posted_at": "2025-11-14T00:00:00Z",
                "description": "Our web scraping engine. Large-scale scraping in production."}


def test_freehire_job_with_scraping_only_in_the_text():
    j = parse_freehire_job(FREEHIRE_JOB)
    assert (j["url"], j["date"]) == ("https://freehire.me/jobs/python-senior-engineer-scrapfly-x", "2025-11-14")
    assert names_scraping(j) and not is_scraping_role(j["title"], j["text"])
    assert not names_scraping({**j, "text": "One mention of scraping."})
    assert names_scraping({**j, "source": "hackernews", "text": "One mention of web crawling."})
    assert not names_scraping({**j, "source": "jobgether"})
    assert not names_scraping({**j, "title": "Scraping Engineer"})  # already shown by the title
    assert not names_scraping({**j, "title": "Product Manager"})
    assert not names_scraping({**j, "title": "Data Sourcing & Partnerships Specialist"})


def _answer(monkeypatch, meta):
    monkeypatch.setattr(open_boards, "_read", lambda url: json.dumps({"data": [FREEHIRE_JOB], "meta": meta}).encode())
    return freehire()


def test_freehire_drops_a_job_too_old(monkeypatch):
    monkeypatch.setitem(FREEHIRE_JOB, "posted_at", "2021-12-22T00:00:00Z")
    assert _answer(monkeypatch, {"total": 1}) == ([], {"freehire": 0})


def test_freehire_counts_a_job_once(monkeypatch):
    jobs, status = _answer(monkeypatch, {"total": 1})
    assert len(jobs) == 1 and status == {"freehire": 1}


@pytest.mark.parametrize("meta", [
    {"total": 1, "ignored_params": [{"param": "countries"}]},
    {"total": 1, "ignored_values": {"regions": ["latam"]}},
    {"total": 9999},
    {},
])
def test_freehire_partial_or_unfiltered_answer_is_an_error(monkeypatch, meta):
    assert _answer(monkeypatch, meta)[1]["freehire"].startswith("error")

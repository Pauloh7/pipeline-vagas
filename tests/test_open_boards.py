"""Header lines and feed items taken from the real sources on 22/12/2026."""
import pytest

from analysis.open_boards import parse_hn_post, parse_wwr_feed, reach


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

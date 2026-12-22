"""Cases taken from the data of 16/12/2026 (see dedup/gold_hard.csv)."""
from dedup.countries import to_iso2
from dedup.grouping import group
from dedup.pairs import (
    Posting,
    country_compatibility,
    himalayas_countries,
    normalize_title,
    overlap,
    shingles,
    title_similarity,
)


def test_himalayas_decorations_leave_the_title():
    assert normalize_title("HR Specialist - Fully Remote | Up to $65/hr") == "hr specialist"
    assert normalize_title("Code Editor Specialist - Fully Remote | Upto $65/hr") == "code editor specialist"
    assert normalize_title("KI-Tester (m/w/d) – Deutschsprachig") == "ki tester deutschsprachig"


def test_different_language_is_not_the_same_title():
    # fuzzy goes above 0.9, but the differing word is the one that tells the jobs apart
    _, mode = title_similarity(
        "Data Verification Assistant with Chinese language", "Data Verification Assistant with Danish language"
    )
    assert mode == "fuzzy"


def test_title_cut_by_himalayas_is_a_prefix():
    h = "Audio Transcription Specialist with finance background (Portuguese (BR regional "
    a = "Audio Transcription Specialist with finance background (Portuguese (BR regional variant) language)"
    assert title_similarity(h, a) == (1.0, "prefix")


def test_short_prefix_does_not_count():
    assert title_similarity("Content Moderator", "Content Moderator with French language")[1] == "fuzzy"


def test_contained_with_one_extra_word():
    _, mode = title_similarity(
        "Staff Software Engineer, ML Performance Optimization",
        "Senior/Staff Software Engineer, ML Performance Optimization",
    )
    assert mode == "contained"


def test_countries():
    assert to_iso2("USA") == "US"
    assert to_iso2("United Kingdom") == "GB"
    assert to_iso2("Lao People's Democratic Republic") == "LA"
    assert to_iso2("DE") == "DE"
    for not_a_country in ("Europe", "Remote", "Any city", "European Union", "US | EU", "", None):
        assert to_iso2(not_a_country) is None
    assert himalayas_countries("Thailand; Vietnam") == {"TH", "VN"}
    assert country_compatibility(frozenset({"TH"}), "VN") == "conflict"
    assert country_compatibility(frozenset(), "VN") == "unknown"


def test_overlap_contained_text_and_tiny_text():
    long = shingles(" ".join(f"word{i}" for i in range(40)))
    part = shingles(" ".join(f"word{i}" for i in range(30)))
    assert overlap(long, part) == 1.0
    tiny = shingles("one two three four five six seven")
    assert overlap(tiny, tiny) is None  # fewer than 10 shingles: no evidence


def _posting(key, source, title, country, text, company="x"):
    location = country if source == "himalayas" else None
    return Posting(key, source, company, title, location, None if source == "himalayas" else country, shingles(text))


TEXT = " ".join(f"term{i}" for i in range(60))
OTHER = " ".join(f"other{i}" for i in range(60))


def test_same_text_in_different_countries_does_not_merge():
    postings = [
        _posting("h1", "himalayas", "Affiliate Manager", "Serbia", TEXT),
        _posting("a1", "ashby", "Affiliate Manager", "Serbia", TEXT),
        _posting("a2", "ashby", "Affiliate Manager", "Romania", TEXT),
    ]
    mapping, dec = group(postings)
    assert dec[0]["decision"] == "same_job"
    assert mapping["h1"] == mapping["a1"] != mapping["a2"]


def test_region_with_several_groups_is_ambiguous_and_does_not_merge_groups():
    postings = [
        _posting("h1", "himalayas", "Team Lead EMEA", "Italy; Germany", TEXT),
        _posting("a1", "lever", "Team Lead EMEA", "IT", TEXT),
        _posting("a2", "lever", "Team Lead EMEA", "DE", TEXT),
    ]
    mapping, dec = group(postings)
    assert dec[0]["decision"] == "ambiguous"
    assert len({mapping["h1"], mapping["a1"], mapping["a2"]}) == 3


def test_no_description_does_not_merge():
    postings = [
        _posting("h1", "himalayas", "Junior Recruiter with Italian", "Ukraine", TEXT),
        _posting("a1", "lever", "Junior Recruiter with Italian", "UA", ""),
    ]
    _, dec = group(postings)
    assert dec[0]["decision"] == "no_match"


def test_same_country_different_text_picks_the_text():
    postings = [
        _posting("h1", "himalayas", "Audio Transcription Specialist (Khmer language)", "Cambodia", TEXT),
        _posting("a1", "lever", "Audio Transcription Specialist (Khmer language)", "KH", OTHER),
        _posting("a2", "lever", "Audio Transcription Specialist (Khmer language)", "KH", TEXT),
    ]
    mapping, dec = group(postings)
    assert dec[0]["decision"] == "same_job"
    assert mapping["h1"] == mapping["a2"] != mapping["a1"]


def test_ats_same_title_country_and_text_become_one_group():
    postings = [
        _posting("a1", "lever", "AI/ML Data Contributor", "US", TEXT),
        _posting("a2", "lever", "AI/ML Data Contributor", "US", TEXT),
        _posting("a3", "lever", "AI/ML Data Contributor", "CA", TEXT),
    ]
    mapping, _ = group(postings)
    assert mapping["a1"] == mapping["a2"] != mapping["a3"]


def test_stabilize_keeps_the_key_when_a_posting_with_a_smaller_key_joins():
    from dedup.grouping import stabilize
    old = {"b": "b", "c": "b", "x": "x"}
    new = {"a": "a", "b": "a", "c": "a", "x": "x"}  # "a" joined the group of b and c
    assert stabilize(new, old) == {"a": "b", "b": "b", "c": "b", "x": "x"}


def test_stabilize_split_group_does_not_repeat_a_key():
    from dedup.grouping import stabilize
    old = {"b": "b", "c": "b", "d": "b"}
    new = {"b": "b", "c": "b", "d": "d"}  # d left the group
    r = stabilize(new, old)
    assert r["b"] == r["c"] == "b" and r["d"] != "b"


def test_stabilize_without_history_uses_the_smallest_key():
    from dedup.grouping import stabilize
    assert stabilize({"a": "a", "b": "a"}, {}) == {"a": "a", "b": "a"}


def test_stabilize_is_idempotent():
    from dedup.grouping import stabilize
    new = {"a": "a", "b": "a", "c": "c"}
    once = stabilize(new, {})
    assert stabilize(new, once) == once

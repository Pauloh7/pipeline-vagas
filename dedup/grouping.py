"""Groups postings into jobs.

Job = postings from the same company with the same title, the same country and
the same text. Example (tsmg, 16/12/2026): "AI/ML Data Contributor" appears 78
times on Lever, once per US city, with the same description; Himalayas shows
one per country.

1. ATS groups: two postings on the same board go into the same group when the
   normalized title is equal, the ISO country is equal (and known) and the
   description >= DESCRIPTION_THRESHOLD.
2. Each Himalayas posting looks for ATS groups with some posting of the same
   title (pairs.SAME_TITLE_MODES, in that order of priority), a compatible country
   and a description overlap >= DESCRIPTION_THRESHOLD (pairs.overlap).
   One group only: it joins it. More than one: 'ambiguous', it stays alone and
   does not merge groups. None: 'no_match'.
Without a description on one side there is no text evidence: no merge.
"""
from collections import defaultdict

from .pairs import (
    SAME_TITLE_MODES,
    Posting,
    ats_country,
    country_compatibility,
    himalayas_countries,
    jaccard,
    normalize_title,
    overlap,
    title_similarity,
)

DESCRIPTION_THRESHOLD = 0.9
MODE_ORDER = ("equal", "prefix", "contained")


class _UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def ats_groups(ats_postings: list[Posting]) -> dict[str, str]:
    """posting_key -> group key (the smallest posting_key in the group)."""
    uf = _UnionFind()
    blocks = defaultdict(list)
    for p in ats_postings:
        uf.find(p.posting_key)
        country = ats_country(p.country_text)
        if country and p.description:
            blocks[(p.source, p.company_slug, normalize_title(p.title), country)].append(p)
    for members in blocks.values():
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                if uf.find(a.posting_key) == uf.find(b.posting_key):
                    continue
                j = jaccard(a.description, b.description)
                if j is not None and j >= DESCRIPTION_THRESHOLD:
                    uf.union(a.posting_key, b.posting_key)
    return {p.posting_key: uf.find(p.posting_key) for p in ats_postings}


def link_himalayas(himalayas_postings: list[Posting], ats_postings: list[Posting], group_of: dict[str, str]):
    """One decision per Himalayas posting, with the evidence."""
    ats_by_company = defaultdict(list)
    for a in ats_postings:
        ats_by_company[a.company_slug].append(a)

    for h in himalayas_postings:
        hc = himalayas_countries(h.location_text)
        by_mode = defaultdict(lambda: defaultdict(list))  # mode -> group -> postings that matched
        for a in ats_by_company.get(h.company_slug, []):
            score, mode = title_similarity(h.title, a.title)
            if mode not in SAME_TITLE_MODES:
                continue
            if country_compatibility(hc, ats_country(a.country_text)) != "compatible":
                continue
            s = overlap(h.description, a.description)
            if s is None or s < DESCRIPTION_THRESHOLD:
                continue
            by_mode[mode][group_of[a.posting_key]].append((a.posting_key, round(score, 4), mode, round(s, 4)))

        # an equal title wins over a prefix, and a prefix over contained:
        # "with Russian language" matches one group as equal and
        # "with Russian (UA) language" as contained; only the equal one counts.
        evidence = next((by_mode[m] for m in MODE_ORDER if by_mode.get(m)), {})
        if len(evidence) == 1:
            (grp, ev), = evidence.items()
            decision = "same_job"
        elif len(evidence) > 1:
            grp, ev, decision = None, [x for v in evidence.values() for x in v], "ambiguous"
        else:
            grp, ev, decision = None, [], "no_match"
        yield {
            "himalayas_key": h.posting_key,
            "company_slug": h.company_slug,
            "decision": decision,
            "ats_group": grp,
            "candidate_group_count": len(evidence),
            "best_title_score": max((x[1] for x in ev), default=None),
            "best_description_score": max((x[3] for x in ev), default=None),
        }


def group(postings: list[Posting]):
    """Returns (map posting_key -> job_key, Himalayas decisions)."""
    ats = [p for p in postings if p.source != "himalayas"]
    him = [p for p in postings if p.source == "himalayas"]
    group_of = ats_groups(ats)
    decisions = list(link_himalayas(him, ats, group_of))
    mapping = dict(group_of)
    for d in decisions:
        mapping[d["himalayas_key"]] = d["ats_group"] if d["decision"] == "same_job" else d["himalayas_key"]
    return mapping, decisions


def stabilize(new_map: dict[str, str], old_map: dict[str, str]) -> dict[str, str]:
    """Replaces the keys of the new groups with those of the previous run, when possible.

    Without this, a job's key (the smallest posting_key in the group) changes
    when a posting with a smaller key joins, and the job's extraction is redone
    and paid for again. Rule: each new group inherits the old key that most of
    its postings had; bigger groups choose first; an old key already taken by
    another group (a group that split) is not repeated, and the group gets its
    smallest posting_key or, if that one is also taken, a key derived from it.
    """
    import hashlib
    from collections import Counter, defaultdict

    members: dict[str, list[str]] = defaultdict(list)
    for posting, grp in new_map.items():
        members[grp].append(posting)

    taken: set[str] = set()
    replacement: dict[str, str] = {}
    for grp, postings in sorted(members.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        votes = Counter(old_map[p] for p in postings if p in old_map)
        chosen = next((k for k, _ in sorted(votes.items(), key=lambda kv: (-kv[1], kv[0])) if k not in taken), None)
        if chosen is None:
            chosen = min(postings)
            if chosen in taken:
                chosen = hashlib.md5(f"group|{chosen}".encode()).hexdigest()
        taken.add(chosen)
        replacement[grp] = chosen
    return {p: replacement[g] for p, g in new_map.items()}

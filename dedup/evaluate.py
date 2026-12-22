"""Compares the grouping decisions with the hand-labeled gold sets.

Usage: python -m dedup.evaluate data/jobs.duckdb

gold.csv: random sample (seed 20261216) of Himalayas postings from the
companies that are in both sources, without the ones I had looked at while
tuning the rules. gold_hard.csv: the cases that motivated the rules.

Labels:
- same_job: correct if the Himalayas posting landed in the group of the labeled ATS posting;
- no_match / no_evidence: the algorithm must not link it to any group;
- ambiguous: the algorithm must return 'ambiguous' (do not merge, and flag it);
- undetermined: left out of the counts.
"""
import csv
import sys
from collections import Counter
from pathlib import Path

import duckdb

from .grouping import group
from .pairs import load

FOLDER = Path(__file__).parent
GOLD_SETS = {"random": FOLDER / "gold.csv", "hard": FOLDER / "gold_hard.csv"}


def read(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def evaluate(mapping: dict, decisions: list[dict], gold: list[dict]) -> dict:
    decision_of = {d["himalayas_key"]: d["decision"] for d in decisions}
    c = Counter()
    errors = []
    for g in gold:
        h, label = g["himalayas_key"], g["label"]
        if label == "undetermined":
            c["undetermined"] += 1
            continue
        if h not in decision_of or (label == "same_job" and g["ats_key"] not in mapping):
            c["missing_from_data"] += 1
            errors.append((g["n"], "gold posting is no longer in the data", g["himalayas_title"]))
            continue
        decision = decision_of[h]
        linked = decision == "same_job"
        if label == "same_job":
            if linked and mapping[h] == mapping[g["ats_key"]]:
                c["tp"] += 1
            else:
                c["fn"] += 1
                if linked:
                    c["fp"] += 1  # linked, but to the wrong group
                errors.append((g["n"], "linked to the wrong group" if linked else f"not linked ({decision})", g["himalayas_title"]))
        elif label in ("no_match", "no_evidence"):
            if linked:
                c["fp"] += 1
                errors.append((g["n"], f"linked a posting labeled {label}", g["himalayas_title"]))
            else:
                c["tn"] += 1
        elif label == "ambiguous":
            if decision == "ambiguous":
                c["ambiguous_ok"] += 1
            else:
                c["ambiguous_wrong"] += 1
                if linked:
                    c["fp"] += 1
                errors.append((g["n"], f"expected ambiguous, got {decision}", g["himalayas_title"]))
        else:
            raise ValueError(f"unknown label in the gold set: {label!r} (row {g['n']})")
    precision = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else None
    recall = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else None
    return {"counts": dict(c), "precision": precision, "recall": recall, "errors": errors}


def main():
    con = duckdb.connect(sys.argv[1], read_only=True)
    mapping, decisions = group(load(con))
    failed = False
    for name, path in GOLD_SETS.items():
        gold = read(path)
        r = evaluate(mapping, decisions, gold)
        print(f"[{name}] {len(gold)} postings {dict(Counter(g['label'] for g in gold))}")
        print(f"   counts: {r['counts']}")
        print(f"   precision: {r['precision']}  recall: {r['recall']}")
        for e in r["errors"]:
            print("   error:", e)
        failed |= bool(r["errors"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

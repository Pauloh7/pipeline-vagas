"""Measures the extraction against hand-labeled gold sets.

Usage: python -m extraction.evaluate data/jobs.duckdb extraction/gold_tuning.json [ollama|claude]

A gold skill is found = some accepted item (after the evidence check) with the
same normalized name, or that contains the name as whole words
("Excel/Sheets" finds "Excel" and "Sheets").
Precision = accepted items that match some gold skill.
"""
import json
import re
import sys
import unicodedata

import duckdb

from .llm import ExtractionError, extract
from .schema import validate
from .seniority import seniority_from_title


def _tokens(s: str) -> list[str]:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9#+]+", s)


def matches(item: str, gold: str) -> bool:
    ti, tg = _tokens(item), _tokens(gold)
    if not ti or not tg:
        return False
    if ti == tg:
        return True
    n = len(tg)
    return any(ti[i : i + n] == tg for i in range(len(ti) - n + 1))


def evaluate_one(result: dict, gold: dict, title: str) -> dict:
    items = [s["skill"] for s in result["skills"]]
    found = [g for g in gold["skills"] if any(matches(i, g) for i in items)]
    correct = [i for i in items if any(matches(i, g) for g in gold["skills"])]
    return {
        "gold": len(gold["skills"]),
        "found": len(found),
        "items": len(items),
        "correct_items": len(correct),
        "wrong_items": [i for i in items if i not in correct],
        "missed": [g for g in gold["skills"] if g not in found],
        "years_ok": result["min_years_experience"] == gold["min_years_experience"],
        "seniority_ok": seniority_from_title(title) == gold["seniority"],
    }


def main():
    db_path, gold_path = sys.argv[1], sys.argv[2]
    provider = sys.argv[3] if len(sys.argv) > 3 else "ollama"
    if provider == "claude":
        from .claude import extract as provider_extract
    else:
        provider_extract = extract
    cost = 0.0
    gold_set = json.load(open(gold_path, encoding="utf-8"))
    con = duckdb.connect(db_path, read_only=True)
    tot = {"gold": 0, "found": 0, "items": 0, "correct_items": 0, "years_ok": 0, "seniority_ok": 0, "errors": 0}
    for g in gold_set:
        title, text = con.sql(
            "select p.title, p.description_text from main.fct_job j join main.int_posting p "
            "on p.posting_key = j.representative_key where j.job_key = ?", params=[g["job_key"]]
        ).fetchall()[0]
        try:
            req, meta = provider_extract(title, text)
            cost += meta.get("cost_usd") or 0
        except ExtractionError as e:
            tot["errors"] += 1
            print(f"ERROR {g['title']}: {e}")
            continue
        r = evaluate_one(validate(req, text), g, title)
        for k in ("gold", "found", "items", "correct_items"):
            tot[k] += r[k]
        tot["years_ok"] += r["years_ok"]
        tot["seniority_ok"] += r["seniority_ok"]
        print(f"{g['title'][:34]:34s} coverage {r['found']}/{r['gold']}  precision {r['correct_items']}/{r['items']}"
              f"  years {'ok' if r['years_ok'] else 'X'}  seniority {'ok' if r['seniority_ok'] else 'X'}")
        print(f"     missed: {r['missed']}")
        print(f"     wrong : {r['wrong_items']}")
    n = len(gold_set)
    print(f"\nTOTAL coverage {tot['found']}/{tot['gold']} = {tot['found'] / tot['gold']:.2f}"
          f" | precision {tot['correct_items']}/{tot['items']} = {tot['correct_items'] / max(1, tot['items']):.2f}"
          f" | years {tot['years_ok']}/{n} | seniority {tot['seniority_ok']}/{n} | errors {tot['errors']}"
          f" | cost US$ {cost:.4f}")


if __name__ == "__main__":
    main()

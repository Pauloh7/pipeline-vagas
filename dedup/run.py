"""Runs the grouping and writes the result to DuckDB, in the `dedup` schema.

Usage: python -m dedup.run data/jobs.duckdb

Reads main.int_posting (dbt) and writes:
- dedup.posting_group: posting_key -> job_key, for ALL postings
  (a posting outside the shared companies is its own group);
- dedup.himalayas_decision: one row per Himalayas posting of the shared
  companies, with the decision and the evidence.
Then run the dbt marts that read these tables.
"""
import sys
from collections import Counter
from datetime import datetime, timezone

import duckdb

from .grouping import group, stabilize
from .pairs import load


def run(db_path: str) -> dict:
    con = duckdb.connect(db_path)
    try:
        postings = load(con)
        raw_map, decisions = group(postings)
        exists = con.sql(
            "select count(*) from information_schema.tables where table_schema = 'dedup' and table_name = 'posting_group'"
        ).fetchall()[0][0]
        old = dict(con.sql("select posting_key, job_key from dedup.posting_group").fetchall()) if exists else {}
        everyone = [k for (k,) in con.sql("select posting_key from main.int_posting").fetchall()]
        missing = set(raw_map) - set(everyone)
        if missing:
            raise RuntimeError(f"{len(missing)} grouping keys are not in int_posting")
        # every posting is included (outside the shared companies, each is its own group),
        # and the keys stay stable across runs (see grouping.stabilize)
        mapping = stabilize({k: raw_map.get(k, k) for k in everyone}, old)
        for d in decisions:
            if d["ats_group"] is not None:
                d["ats_group"] = mapping[d["ats_group"]]
        now = datetime.now(timezone.utc)

        con.execute("create schema if not exists dedup")
        con.execute("begin")
        con.execute(
            "create or replace table dedup.posting_group "
            "(posting_key varchar primary key, job_key varchar not null, run_at timestamptz not null)"
        )
        con.executemany(
            "insert into dedup.posting_group values (?, ?, ?)",
            [(k, mapping[k], now) for k in everyone],
        )
        con.execute(
            """create or replace table dedup.himalayas_decision (
                himalayas_key varchar primary key, company_slug varchar not null, decision varchar not null,
                ats_group varchar, candidate_group_count integer not null,
                best_title_score double, best_description_score double, run_at timestamptz not null)"""
        )
        con.executemany(
            "insert into dedup.himalayas_decision values (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (d["himalayas_key"], d["company_slug"], d["decision"], d["ats_group"], d["candidate_group_count"],
                 d["best_title_score"], d["best_description_score"], now)
                for d in decisions
            ],
        )
        con.execute("commit")
        return {
            "postings": len(everyone),
            "groups": len(set(mapping.values())),
            "keys_kept": sum(1 for k in everyone if k in old and old[k] == mapping[k]),
            "keys_changed": sum(1 for k in everyone if k in old and old[k] != mapping[k]),
            "decisions": dict(sorted(Counter(d["decision"] for d in decisions).items())),
        }
    finally:
        con.close()


if __name__ == "__main__":
    print(run(sys.argv[1]))

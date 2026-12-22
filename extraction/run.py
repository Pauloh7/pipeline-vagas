"""Extracts the requirements of every job and writes them to an append-only JSONL.

Usage: python -m extraction.run data/jobs.duckdb [--limit N]

File: data/extraction/<model>_<prompt_version>.jsonl, one line per job
(job_key from fct_job, text of the representative posting). Resumes where it
stopped: a job with the same key, the same text hash, the same model and the
same prompt version already written is not redone. Errors are written too
(status 'error', with the reason), so they do not turn into "a job with no
requirements".

Does not write to DuckDB: the run takes hours, and DuckDB accepts a single
writing process; dbt reads the JSONL.
"""
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import ollama

from .llm import MODEL, PROMPT_VERSION, ExtractionError, extract
from .schema import validate
from .seniority import seniority_from_title


def output_path(base: Path, model: str = MODEL, version: str = PROMPT_VERSION) -> Path:
    return base / f"{model.replace(':', '-')}_{version}.jsonl"


def text_hash(title: str, text: str) -> str:
    return hashlib.sha256(f"{title}\n{text}".encode("utf-8")).hexdigest()[:16]


def already_done(path: Path) -> set[tuple[str, str]]:
    """Jobs that do not need to be redone. Errors do not count: they are retried
    on the next run (the new, more recent line is the one dbt uses).
    E.g. on 16/12/2026 a job came back with an empty prompt_eval_count and, run
    again on its own, came back normal; cause not verified."""
    if not path.exists():
        return set()
    done = set()
    with path.open(encoding="utf-8") as f:
        for line in f.read().split("\n"):
            if line.strip():
                r = json.loads(line)
                if r["status"] != "error":
                    done.add((r["job_key"], r["text_hash"]))
    return done


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--output", default="data/extraction")
    args = ap.parse_args(argv)

    con = duckdb.connect(args.db, read_only=True)
    jobs = con.sql(
        """
        select j.job_key, p.title, coalesce(p.description_text, '') as text
        from main.fct_job j
        join main.int_posting p on p.posting_key = j.representative_key
        order by j.job_key
        """
    ).fetchall()
    con.close()

    path = output_path(Path(args.output))
    path.parent.mkdir(parents=True, exist_ok=True)
    done = already_done(path)
    pending = [(k, t, x) for k, t, x in jobs if (k, text_hash(t, x)) not in done]
    if args.limit:
        pending = pending[: args.limit]
    print(f"{len(jobs)} jobs, {len(jobs) - len(pending)} already done, {len(pending)} in this run", flush=True)

    client = ollama.Client()
    start = time.monotonic()
    with path.open("a", encoding="utf-8") as f:
        for i, (key, title, text) in enumerate(pending, 1):
            base = {
                "job_key": key,
                "text_hash": text_hash(title, text),
                "model": MODEL,
                "prompt_version": PROMPT_VERSION,
                "seniority": seniority_from_title(title),
                "extracted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            if len(text.strip()) < 50:
                record = {**base, "status": "no_text", "detail": f"description with {len(text.strip())} characters"}
            else:
                try:
                    req, meta = extract(title, text, client=client)
                    record = {**base, "status": "ok", **validate(req, text), "meta": meta}
                except ExtractionError as e:
                    record = {**base, "status": "error", "detail": str(e)}
                except ollama.ResponseError as e:
                    record = {**base, "status": "error", "detail": f"ollama: {e}"}
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            if i % 25 == 0 or i == len(pending):
                elapsed = time.monotonic() - start
                print(f"{i}/{len(pending)} in {elapsed / 60:.1f} min, ~{elapsed / i * (len(pending) - i) / 3600:.1f} h left", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

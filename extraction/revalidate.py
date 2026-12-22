"""Reapplies schema.validate to the raw answers already written, without calling the model.

Usage: python -m extraction.revalidate data/jobs.duckdb

Reads the latest line of each job in data/extraction/<model>_<version>.jsonl
that has "model_response" and writes the revalidation to
data/extraction/<model>_<version>_revalidated.jsonl (rewritten on every run).
dbt uses the latest line of each job, and the revalidation has
extracted_at = now. It only revalidates if the job text still has the same
hash; a job with new text waits for the next extraction.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import claude
from .batch import _jobs
from .llm import PROMPT_VERSION
from .run import output_path, text_hash
from .schema import Requirements, validate

OUTPUT = Path("data/extraction")


def revalidate(db: str, model: str = claude.MODEL, version: str = PROMPT_VERSION) -> dict:
    origin = output_path(OUTPUT, model, version)
    target = origin.with_name(origin.stem + "_revalidated.jsonl")
    latest: dict[str, dict] = {}
    for line in origin.read_text(encoding="utf-8").split("\n"):
        if line.strip():
            r = json.loads(line)
            latest[r["job_key"]] = r
    jobs = _jobs(db)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    counts = {"revalidated": 0, "no_raw_answer": 0, "text_changed": 0, "not_ok": 0}
    temp = target.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as f:
        for key, r in latest.items():
            if r["status"] != "ok":
                counts["not_ok"] += 1
                continue
            if "model_response" not in r:
                counts["no_raw_answer"] += 1
                continue
            title, text = jobs.get(key, (None, None))
            if title is None or text_hash(title, text) != r["text_hash"]:
                counts["text_changed"] += 1
                continue
            req = Requirements.model_validate(r["model_response"])
            new = {**r, **validate(req, text), "extracted_at": now, "revalidated_from": r["extracted_at"]}
            f.write(json.dumps(new, ensure_ascii=False) + "\n")
            counts["revalidated"] += 1
    temp.replace(target)
    return {**counts, "file": str(target)}


if __name__ == "__main__":
    print(json.dumps(revalidate(sys.argv[1]), ensure_ascii=False))

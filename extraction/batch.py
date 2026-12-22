"""Extraction through the Claude Message Batches API (50% of the price, results within hours).

Usage:
  python -m extraction.batch submit data/jobs.duckdb [--limit N]
  python -m extraction.batch collect data/jobs.duckdb <batch_id>
  python -m extraction.batch wait data/jobs.duckdb <batch_id>   # checks every 5 min and collects at the end
  python -m extraction.batch run data/jobs.duckdb               # submit + wait (used by Dagster)

'submit' sends the jobs that still have no valid extraction in this model's and
prompt version's file, and keeps the text hash of each job in
data/extraction/batches/<batch_id>.json. 'collect' writes to the same JSONL that
extraction.run uses (dbt reads all of them), applying the same evidence check.
A job whose text changed since it was sent, or whose result was not a success,
becomes 'error' and is sent again on the next 'submit'.
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import anthropic
import duckdb
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request
from pydantic import ValidationError

from . import claude
from .llm import PROMPT_VERSION, SYSTEM
from .run import already_done, output_path, text_hash
from .schema import Requirements, validate
from .seniority import seniority_from_title

OUTPUT = Path("data/extraction")
BATCH_DISCOUNT = 0.5


def _jobs(db: str) -> dict[str, tuple[str, str]]:
    con = duckdb.connect(db, read_only=True)
    try:
        rows = con.sql(
            """
            select j.job_key, p.title, coalesce(p.description_text, '')
            from main.fct_job j join main.int_posting p on p.posting_key = j.representative_key
            order by j.job_key
            """
        ).fetchall()
    finally:
        con.close()
    return {k: (t, x) for k, t, x in rows}


def _base(key: str, title: str, text: str) -> dict:
    return {
        "job_key": key,
        "text_hash": text_hash(title, text),
        "model": claude.MODEL,
        "prompt_version": PROMPT_VERSION,
        "seniority": seniority_from_title(title),
        "extracted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def submit(db: str, limit: int | None = None) -> str | None:
    path = output_path(OUTPUT, claude.MODEL, PROMPT_VERSION)
    path.parent.mkdir(parents=True, exist_ok=True)
    done = already_done(path)
    jobs = _jobs(db)
    pending = [(k, t, x) for k, (t, x) in jobs.items() if (k, text_hash(t, x)) not in done]

    no_text = [(k, t, x) for k, t, x in pending if len(x.strip()) < 50]
    if no_text:
        with path.open("a", encoding="utf-8") as f:
            for k, t, x in no_text:
                f.write(json.dumps({**_base(k, t, x), "status": "no_text",
                                    "detail": f"description with {len(x.strip())} characters"}, ensure_ascii=False) + "\n")
    pending = [p for p in pending if len(p[2].strip()) >= 50]
    if limit:
        pending = pending[:limit]
    print(f"{len(jobs)} jobs; {len(no_text)} without text written; {len(pending)} to send", flush=True)
    if not pending:
        return None

    fmt = {"type": "json_schema", "schema": anthropic.transform_schema(Requirements)}
    requests = [
        Request(
            custom_id=k,
            params=MessageCreateParamsNonStreaming(
                model=claude.MODEL,
                max_tokens=claude.MAX_TOKENS,
                system=SYSTEM,
                output_config={"effort": claude.EFFORT, "format": fmt},
                messages=[{"role": "user", "content": f"Job title: {t}\n\nJob posting:\n{x}"}],
            ),
        )
        for k, t, x in pending
    ]
    batch = anthropic.Anthropic().messages.batches.create(requests=requests)
    record = OUTPUT / "batches" / f"{batch.id}.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({
        "batch_id": batch.id, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": claude.MODEL, "prompt_version": PROMPT_VERSION, "effort": claude.EFFORT,
        "hash_by_key": {k: text_hash(t, x) for k, t, x in pending},
    }, ensure_ascii=False), encoding="utf-8")
    print(f"batch {batch.id} sent with {len(requests)} jobs; status {batch.processing_status}", flush=True)
    return batch.id


def _keys_with_error(path: Path) -> set[str]:
    """Keys whose latest line in the file is an error."""
    latest: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8").split(chr(10)):
        if line.strip():
            r = json.loads(line)
            latest[r["job_key"]] = r
    return {k for k, r in latest.items() if r["status"] == "error"}


def collect(db: str, batch_id: str, errors_only: bool = False) -> dict:
    client = anthropic.Anthropic()
    batch = client.messages.batches.retrieve(batch_id)
    if batch.processing_status != "ended":
        return {"batch_status": batch.processing_status, "counts": batch.request_counts.to_dict()}

    sent = json.loads((OUTPUT / "batches" / f"{batch_id}.json").read_text(encoding="utf-8"))
    jobs = _jobs(db)
    path = output_path(OUTPUT, sent["model"], sent["prompt_version"])
    input_usd, output_usd = claude.PRICE[sent["model"]]
    counts: dict[str, int] = {}
    cost = 0.0
    seen = set()
    # --errors-only: collects again (at no cost) only the jobs whose latest line is an error
    target = _keys_with_error(path) if errors_only else None
    with path.open("a", encoding="utf-8") as f:
        for res in client.messages.batches.results(batch_id):
            key = res.custom_id
            if target is not None and key not in target:
                continue
            seen.add(key)
            title, text = jobs.get(key, ("", ""))
            base = _base(key, title, text)
            if key not in jobs or base["text_hash"] != sent["hash_by_key"].get(key):
                rec = {**base, "status": "error", "detail": "job disappeared or its text changed since the batch was sent"}
            elif res.result.type != "succeeded":
                error = getattr(res.result, "error", None)
                rec = {**base, "status": "error", "detail": f"batch: {res.result.type} {getattr(error, 'type', '') if error else ''}".strip()}
            else:
                msg = res.result.message
                u = msg.usage
                c = (u.input_tokens / 1e6 * input_usd + u.output_tokens / 1e6 * output_usd) * BATCH_DISCOUNT
                cost += c
                meta = {"model": msg.model, "prompt_version": sent["prompt_version"], "effort": sent["effort"],
                        "input_tokens": u.input_tokens, "output_tokens": u.output_tokens, "cost_usd": round(c, 6),
                        "seconds": None, "done_reason": msg.stop_reason, "batch_id": batch_id}
                answer = next((b.text for b in msg.content if b.type == "text"), None)
                if msg.stop_reason != "end_turn" or answer is None:
                    rec = {**base, "status": "error", "detail": f"answer did not finish: stop_reason={msg.stop_reason}", "meta": meta}
                else:
                    try:
                        req = Requirements.model_validate_json(answer)
                        # raw answer kept so it can be revalidated later without paying again
                        rec = {**base, "status": "ok", **validate(req, text), "meta": meta,
                               "model_response": req.model_dump()}
                    except ValidationError as e:
                        rec = {**base, "status": "error", "detail": f"JSON outside the schema: {e.errors()[:2]}", "meta": meta}
            counts[rec["status"]] = counts.get(rec["status"], 0) + 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    missing = (target if target is not None else set(sent["hash_by_key"])) - seen
    return {"batch_status": "ended", "written": counts, "without_result": len(missing),
            "estimated_cost_usd": round(cost, 4), "file": str(path)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["submit", "collect", "wait", "run"])
    ap.add_argument("db")
    ap.add_argument("batch_id", nargs="?")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--errors-only", action="store_true", help="collect: only jobs whose latest line is an error")
    a = ap.parse_args(argv)
    if a.action == "submit":
        submit(a.db, a.limit)
        return 0
    if a.action == "run":
        a.batch_id = submit(a.db, a.limit)
        if a.batch_id is None:
            return 0
    if a.action == "collect":
        print(json.dumps(collect(a.db, a.batch_id, a.errors_only), ensure_ascii=False))
    else:
        while True:
            r = collect(a.db, a.batch_id)
            print(datetime.now().strftime("%H:%M"), json.dumps(r, ensure_ascii=False), flush=True)
            if r["batch_status"] == "ended":
                break
            time.sleep(300)
    return 0


if __name__ == "__main__":
    sys.exit(main())

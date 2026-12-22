"""Shared base: every board becomes one record in the status manifest (ok / empty / error).

A board with no jobs and a board that failed are different things: never
record an error as "0 jobs".
"""
import json
from datetime import datetime, timezone

import scrapy
import yaml


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class BoardSpider(scrapy.Spider):
    source: str = ""

    def boards(self) -> list[str]:
        with open(self.settings.get("COMPANIES_FILE"), encoding="utf-8") as f:
            return yaml.safe_load(f).get(self.source) or []

    def job(self, board: str, job_id: str, payload: dict) -> dict:
        return {
            "kind": "job",
            "source": self.source,
            "board": board,
            "source_id": str(job_id),
            "collected_at": utc_now(),
            "payload": payload,
        }

    def status(self, board: str, status: str, count: int, detail: str = "") -> dict:
        return {
            "kind": "status",
            "source": self.source,
            "board": board,
            "status": status,  # ok | empty | error | company_not_found
            "job_count": count,
            "detail": detail[:500],
            "collected_at": utc_now(),
        }

    def read_json(self, response):
        """Returns (data, error). A body that is not JSON is an error, not an empty list."""
        try:
            return json.loads(response.text), None
        except (json.JSONDecodeError, ValueError):
            return None, f"HTTP {response.status}, body is not JSON: {response.text[:200]!r}"

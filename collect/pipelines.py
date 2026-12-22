"""Writes the raw layer as JSONL, untransformed.

data/raw/<source>/dt=<YYYY-MM-DD>/<run_id>_<spider>_jobs.jsonl
data/raw/<source>/dt=<YYYY-MM-DD>/<run_id>_<spider>_status.jsonl
"""
import json
from datetime import datetime, timezone
from pathlib import Path


class RawJsonlPipeline:
    def __init__(self, crawler):
        self.crawler = crawler

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    def open_spider(self):
        spider = self.crawler.spider
        now = datetime.now(timezone.utc)
        self.run_id = now.strftime("%Y%m%dT%H%M%SZ")
        self.folder = Path(self.crawler.settings.get("RAW_DIR")) / spider.source / f"dt={now:%Y-%m-%d}"
        self.folder.mkdir(parents=True, exist_ok=True)
        self.files = {}

    def _file(self, kind):
        if kind not in self.files:
            path = self.folder / f"{self.run_id}_{self.crawler.spider.name}_{kind}.jsonl"
            self.files[kind] = path.open("w", encoding="utf-8")
        return self.files[kind]

    def process_item(self, item):
        record = dict(item)
        record["run_id"] = self.run_id
        kind = "jobs" if record.pop("kind") == "job" else "status"
        self._file(kind).write(json.dumps(record, ensure_ascii=False) + "\n")
        return item

    def close_spider(self):
        for f in self.files.values():
            f.close()

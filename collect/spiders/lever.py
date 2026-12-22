"""Lever: GET api.lever.co/v0/postings/{board}?mode=json

Checked on 16/12/2026: existing board -> a list (may be []);
unknown board -> {"ok": false, "error": "Document not found"}.
"""
import scrapy

from .base import BoardSpider

URL = "https://api.lever.co/v0/postings/{}?mode=json"


class LeverSpider(BoardSpider):
    name = source = "lever"

    async def start(self):
        for board in self.boards():
            yield scrapy.Request(URL.format(board), cb_kwargs={"board": board})

    def parse(self, response, board):
        data, error = self.read_json(response)
        if error:
            yield self.status(board, "error", 0, error)
            return
        if response.status != 200 or not isinstance(data, list):
            yield self.status(board, "error", 0, f"HTTP {response.status}: {str(data)[:200]}")
            return
        for job in data:
            if not job.get("id"):
                yield self.status(board, "error", 0, f"job without id: {str(job)[:200]}")
                return
        for job in data:
            yield self.job(board, job["id"], job)
        yield self.status(board, "ok" if data else "empty", len(data))

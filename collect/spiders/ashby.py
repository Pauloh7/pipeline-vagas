"""Ashby: GET api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true

Checked on 16/12/2026: existing board -> 200 with {"jobs": [...]};
unknown board -> 200 with a body that is not JSON.
"""
import scrapy

from .base import BoardSpider

URL = "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true"


class AshbySpider(BoardSpider):
    name = source = "ashby"

    async def start(self):
        for board in self.boards():
            yield scrapy.Request(URL.format(board), cb_kwargs={"board": board})

    def parse(self, response, board):
        data, error = self.read_json(response)
        if error:
            yield self.status(board, "error", 0, error)
            return
        if response.status != 200 or not isinstance(data.get("jobs"), list):
            yield self.status(board, "error", 0, f"HTTP {response.status}, no 'jobs' list: {str(data)[:200]}")
            return
        jobs = data["jobs"]
        for job in jobs:
            if not job.get("id"):
                yield self.status(board, "error", 0, f"job without id: {str(job)[:200]}")
                return
        for job in jobs:
            yield self.job(board, job["id"], job)
        yield self.status(board, "ok" if jobs else "empty", len(jobs))

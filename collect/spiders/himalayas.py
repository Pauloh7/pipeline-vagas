"""Himalayas: GET himalayas.app/jobs/api?limit=20[&cursor=...]

Checked on 16/12/2026: response {jobs, nextCursor, totalCount, comments...}.
The "comments" field says (21/08/2026) that the cursor is the preferred way
and that offset will be removed. applicationLink points to himalayas.app
itself, so it cannot be used as a key to match Ashby/Lever.
"""
import scrapy

from .base import BoardSpider

URL = "https://himalayas.app/jobs/api?limit=20"


class HimalayasSpider(BoardSpider):
    name = source = "himalayas"
    board = "feed"

    async def start(self):
        yield scrapy.Request(URL, cb_kwargs={"page": 1})

    def parse(self, response, page):
        data, error = self.read_json(response)
        if error or response.status != 200 or not isinstance((data or {}).get("jobs"), list):
            yield self.status(self.board, "error", 0, error or f"page {page}, HTTP {response.status}: {str(data)[:200]}")
            return
        jobs = data["jobs"]
        for job in jobs:
            if not job.get("guid"):
                yield self.status(self.board, "error", 0, f"page {page}, job without guid: {str(job)[:200]}")
                return
        for job in jobs:
            yield self.job(self.board, job["guid"], job)
        yield self.status(self.board, "ok" if jobs else "empty", len(jobs), f"page {page}, totalCount={data.get('totalCount')}")

        cursor = data.get("nextCursor")
        if cursor and jobs and page < self.settings.getint("HIMALAYAS_MAX_PAGES"):
            yield scrapy.Request(
                f"{URL}&cursor={cursor}", cb_kwargs={"page": page + 1}
            )

"""Himalayas by company: GET himalayas.app/jobs/api/search?company={slug}&page=N

Searches Himalayas for the companies already collected from the ATS
(companies.yaml), so the same job shows up in both sources. Checked on 16/12/2026:
- 20 jobs per page, paginated by `page` (1, 2, ...), with totalCount;
- a slug that does not exist on Himalayas -> {"ok": false, "errors": "Invalid company"}
  (recorded as 'company_not_found', which is neither an error nor a company without jobs).
"""
import scrapy

from .base import BoardSpider

URL = "https://himalayas.app/jobs/api/search?company={}&page={}"


class HimalayasCompanySpider(BoardSpider):
    name = "himalayas_company"
    source = "himalayas"

    def boards(self):
        import yaml

        with open(self.settings.get("COMPANIES_FILE"), encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        return sorted({b for source in ("ashby", "lever") for b in (cfg.get(source) or [])})

    async def start(self):
        for slug in self.boards():
            yield scrapy.Request(URL.format(slug, 1), cb_kwargs={"slug": slug, "page": 1, "seen": 0})

    def parse(self, response, slug, page, seen):
        data, error = self.read_json(response)
        if error:
            yield self.status(slug, "error", 0, f"page {page}: {error}")
            return
        if data.get("ok") is False and data.get("errors") == "Invalid company":
            yield self.status(slug, "company_not_found", 0, "Invalid company")
            return
        if response.status != 200 or not isinstance(data.get("jobs"), list) or "totalCount" not in data:
            yield self.status(slug, "error", 0, f"page {page}, HTTP {response.status}: {str(data)[:200]}")
            return
        jobs = data["jobs"]
        for job in jobs:
            if not job.get("guid"):
                yield self.status(slug, "error", 0, f"page {page}, job without guid: {str(job)[:200]}")
                return
            if job.get("companySlug") != slug:
                yield self.status(slug, "error", 0, f"page {page}, job from another company: {job.get('companySlug')}")
                return
        for job in jobs:
            yield self.job(slug, job["guid"], job)
        seen += len(jobs)
        total = data["totalCount"]
        yield self.status(slug, "ok" if jobs else "empty", len(jobs), f"page {page}, totalCount={total}")

        if jobs and seen < total:
            yield scrapy.Request(
                URL.format(slug, page + 1), cb_kwargs={"slug": slug, "page": page + 1, "seen": seen}
            )
        elif seen != total:
            # empty page before the total, or more jobs than the total: the list is incomplete
            yield self.status(slug, "error", 0, f"read {seen} jobs, totalCount={total}")

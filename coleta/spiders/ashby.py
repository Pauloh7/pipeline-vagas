"""Ashby: GET api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true

Conferido em 16/12/2026: board existente -> 200 com {"jobs": [...]};
board inexistente -> 200 com corpo que não é JSON.
"""
import scrapy

from .base import BoardSpider

URL = "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true"


class AshbySpider(BoardSpider):
    name = fonte = "ashby"

    async def start(self):
        for board in self.boards():
            yield scrapy.Request(URL.format(board), cb_kwargs={"board": board})

    def parse(self, response, board):
        dados, erro = self.ler_json(response)
        if erro:
            yield self.status(board, "erro", 0, erro)
            return
        if response.status != 200 or not isinstance(dados.get("jobs"), list):
            yield self.status(board, "erro", 0, f"HTTP {response.status}, sem lista 'jobs': {str(dados)[:200]}")
            return
        jobs = dados["jobs"]
        for job in jobs:
            if not job.get("id"):
                yield self.status(board, "erro", 0, f"vaga sem id: {str(job)[:200]}")
                return
        for job in jobs:
            yield self.vaga(board, job["id"], job)
        yield self.status(board, "ok" if jobs else "vazio", len(jobs))

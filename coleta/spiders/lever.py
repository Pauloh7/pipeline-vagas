"""Lever: GET api.lever.co/v0/postings/{board}?mode=json

Conferido em 16/12/2026: board existente -> lista (pode ser []);
board inexistente -> {"ok": false, "error": "Document not found"}.
"""
import scrapy

from .base import BoardSpider

URL = "https://api.lever.co/v0/postings/{}?mode=json"


class LeverSpider(BoardSpider):
    name = fonte = "lever"

    async def start(self):
        for board in self.boards():
            yield scrapy.Request(URL.format(board), cb_kwargs={"board": board})

    def parse(self, response, board):
        dados, erro = self.ler_json(response)
        if erro:
            yield self.status(board, "erro", 0, erro)
            return
        if response.status != 200 or not isinstance(dados, list):
            yield self.status(board, "erro", 0, f"HTTP {response.status}: {str(dados)[:200]}")
            return
        for job in dados:
            if not job.get("id"):
                yield self.status(board, "erro", 0, f"vaga sem id: {str(job)[:200]}")
                return
        for job in dados:
            yield self.vaga(board, job["id"], job)
        yield self.status(board, "ok" if dados else "vazio", len(dados))

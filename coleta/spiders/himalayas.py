"""Himalayas: GET himalayas.app/jobs/api?limit=20[&cursor=...]

Conferido em 16/12/2026: resposta {jobs, nextCursor, totalCount, comments...}.
O campo "comments" diz (21/08/2026) que o cursor é o jeito preferido e o
offset vai sair. O applicationLink aponta para o próprio himalayas.app,
então não serve de chave para casar com Ashby/Lever.
"""
import scrapy

from .base import BoardSpider

URL = "https://himalayas.app/jobs/api?limit=20"


class HimalayasSpider(BoardSpider):
    name = fonte = "himalayas"
    board = "feed"

    async def start(self):
        yield scrapy.Request(URL, cb_kwargs={"pagina": 1})

    def parse(self, response, pagina):
        dados, erro = self.ler_json(response)
        if erro or response.status != 200 or not isinstance((dados or {}).get("jobs"), list):
            yield self.status(self.board, "erro", 0, erro or f"pág {pagina}, HTTP {response.status}: {str(dados)[:200]}")
            return
        jobs = dados["jobs"]
        for job in jobs:
            if not job.get("guid"):
                yield self.status(self.board, "erro", 0, f"pág {pagina}, vaga sem guid: {str(job)[:200]}")
                return
        for job in jobs:
            yield self.vaga(self.board, job["guid"], job)
        yield self.status(self.board, "ok" if jobs else "vazio", len(jobs), f"pág {pagina}, totalCount={dados.get('totalCount')}")

        cursor = dados.get("nextCursor")
        if cursor and jobs and pagina < self.settings.getint("HIMALAYAS_MAX_PAGINAS"):
            yield scrapy.Request(
                f"{URL}&cursor={cursor}", cb_kwargs={"pagina": pagina + 1}
            )

"""Himalayas por empresa: GET himalayas.app/jobs/api/search?company={slug}&page=N

Busca no Himalayas as empresas que já coletamos pelo ATS (empresas.yaml),
para ter a mesma vaga nas duas fontes. Conferido em 16/12/2026:
- 20 vagas por página, paginação por `page` (1, 2, ...), com totalCount;
- slug que não existe no Himalayas -> {"ok": false, "errors": "Invalid company"}
  (fica como 'empresa_inexistente', que não é erro nem empresa sem vaga).
"""
import scrapy

from .base import BoardSpider

URL = "https://himalayas.app/jobs/api/search?company={}&page={}"


class HimalayasEmpresaSpider(BoardSpider):
    name = "himalayas_empresa"
    fonte = "himalayas"

    def boards(self):
        import yaml

        with open(self.settings.get("EMPRESAS_FILE"), encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        return sorted({b for fonte in ("ashby", "lever") for b in (cfg.get(fonte) or [])})

    async def start(self):
        for slug in self.boards():
            yield scrapy.Request(URL.format(slug, 1), cb_kwargs={"slug": slug, "pagina": 1, "vistas": 0})

    def parse(self, response, slug, pagina, vistas):
        dados, erro = self.ler_json(response)
        if erro:
            yield self.status(slug, "erro", 0, f"pág {pagina}: {erro}")
            return
        if dados.get("ok") is False and dados.get("errors") == "Invalid company":
            yield self.status(slug, "empresa_inexistente", 0, "Invalid company")
            return
        if response.status != 200 or not isinstance(dados.get("jobs"), list) or "totalCount" not in dados:
            yield self.status(slug, "erro", 0, f"pág {pagina}, HTTP {response.status}: {str(dados)[:200]}")
            return
        jobs = dados["jobs"]
        for job in jobs:
            if not job.get("guid"):
                yield self.status(slug, "erro", 0, f"pág {pagina}, vaga sem guid: {str(job)[:200]}")
                return
            if job.get("companySlug") != slug:
                yield self.status(slug, "erro", 0, f"pág {pagina}, vaga de outra empresa: {job.get('companySlug')}")
                return
        for job in jobs:
            yield self.vaga(slug, job["guid"], job)
        vistas += len(jobs)
        total = dados["totalCount"]
        yield self.status(slug, "ok" if jobs else "vazio", len(jobs), f"pág {pagina}, totalCount={total}")

        if jobs and vistas < total:
            yield scrapy.Request(
                URL.format(slug, pagina + 1), cb_kwargs={"slug": slug, "pagina": pagina + 1, "vistas": vistas}
            )
        elif vistas != total:
            # página vazia antes do total, ou mais vagas que o total: lista incompleta
            yield self.status(slug, "erro", 0, f"lidas {vistas} vagas, totalCount={total}")

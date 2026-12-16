"""Grava o bruto em JSONL (camada raw, sem transformação).

data/raw/<fonte>/dt=<AAAA-MM-DD>/<execucao>_vagas.jsonl
data/raw/<fonte>/dt=<AAAA-MM-DD>/<execucao>_status.jsonl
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
        agora = datetime.now(timezone.utc)
        self.execucao = agora.strftime("%Y%m%dT%H%M%SZ")
        self.pasta = Path(self.crawler.settings.get("RAW_DIR")) / spider.fonte / f"dt={agora:%Y-%m-%d}"
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.arquivos = {}

    def _arquivo(self, tipo):
        if tipo not in self.arquivos:
            caminho = self.pasta / f"{self.execucao}_{self.crawler.spider.name}_{tipo}.jsonl"
            self.arquivos[tipo] = caminho.open("w", encoding="utf-8")
        return self.arquivos[tipo]

    def process_item(self, item):
        registro = dict(item)
        registro["execucao"] = self.execucao
        tipo = "vagas" if registro.pop("tipo") == "vaga" else "status"
        self._arquivo(tipo).write(json.dumps(registro, ensure_ascii=False) + "\n")
        return item

    def close_spider(self):
        for f in self.arquivos.values():
            f.close()

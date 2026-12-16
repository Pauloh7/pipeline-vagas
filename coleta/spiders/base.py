"""Base comum: cada board vira um registro no manifesto (ok / vazio / erro).

Board sem vaga e board que falhou são coisas diferentes: nunca registrar
erro como "0 vagas".
"""
import json
from datetime import datetime, timezone

import scrapy
import yaml


def agora_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class BoardSpider(scrapy.Spider):
    fonte: str = ""

    def boards(self) -> list[str]:
        with open(self.settings.get("EMPRESAS_FILE"), encoding="utf-8") as f:
            return yaml.safe_load(f).get(self.fonte) or []

    def vaga(self, board: str, job_id: str, payload: dict) -> dict:
        return {
            "tipo": "vaga",
            "fonte": self.fonte,
            "board": board,
            "id_fonte": str(job_id),
            "coletado_em": agora_utc(),
            "payload": payload,
        }

    def status(self, board: str, situacao: str, qtd: int, detalhe: str = "") -> dict:
        return {
            "tipo": "status",
            "fonte": self.fonte,
            "board": board,
            "situacao": situacao,  # ok | vazio | erro | empresa_inexistente
            "qtd_vagas": qtd,
            "detalhe": detalhe[:500],
            "coletado_em": agora_utc(),
        }

    def ler_json(self, response):
        """Devolve (dados, erro). Corpo que não é JSON é erro, não lista vazia."""
        try:
            return json.loads(response.text), None
        except (json.JSONDecodeError, ValueError):
            return None, f"HTTP {response.status}, corpo não é JSON: {response.text[:200]!r}"

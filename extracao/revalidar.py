"""Reaplica esquema.validar às respostas cruas já gravadas, sem chamar o modelo.

Uso: python -m extracao.revalidar data/vagas.duckdb

Lê a linha mais recente de cada vaga em data/extracao/<modelo>_<versao>.jsonl
que tenha "resposta_modelo" e grava a revalidação em
data/extracao/<modelo>_<versao>_revalidado.jsonl (reescrito a cada execução).
O dbt usa a linha mais recente de cada vaga, e a revalidação tem
extraido_em = agora. Só revalida se o texto da vaga ainda tem o mesmo hash;
vaga com texto novo fica para a próxima extração.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import claude
from .esquema import Requisitos, validar
from .executar import caminho_saida, hash_texto
from .llm import VERSAO_PROMPT
from .lote import _vagas

SAIDA = Path("data/extracao")


def revalidar(db: str, modelo: str = claude.MODELO, versao: str = VERSAO_PROMPT) -> dict:
    origem = caminho_saida(SAIDA, modelo, versao)
    destino = origem.with_name(origem.stem + "_revalidado.jsonl")
    ultima: dict[str, dict] = {}
    for linha in origem.read_text(encoding="utf-8").split("\n"):
        if linha.strip():
            r = json.loads(linha)
            ultima[r["chave_grupo"]] = r
    vagas = _vagas(db)
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    contagem = {"revalidadas": 0, "sem_resposta_crua": 0, "texto_mudou": 0, "nao_ok": 0}
    temp = destino.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as f:
        for chave, r in ultima.items():
            if r["situacao"] != "ok":
                contagem["nao_ok"] += 1
                continue
            if "resposta_modelo" not in r:
                contagem["sem_resposta_crua"] += 1
                continue
            titulo, texto = vagas.get(chave, (None, None))
            if titulo is None or hash_texto(titulo, texto) != r["hash_texto"]:
                contagem["texto_mudou"] += 1
                continue
            req = Requisitos.model_validate(r["resposta_modelo"])
            novo = {**r, **validar(req, texto), "extraido_em": agora, "revalidado_de": r["extraido_em"]}
            f.write(json.dumps(novo, ensure_ascii=False) + "\n")
            contagem["revalidadas"] += 1
    temp.replace(destino)
    return {**contagem, "arquivo": str(destino)}


if __name__ == "__main__":
    print(json.dumps(revalidar(sys.argv[1]), ensure_ascii=False))

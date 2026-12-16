"""Extrai requisitos de todas as vagas e grava em JSONL só de acréscimo.

Uso: python -m extracao.executar data/vagas.duckdb [--limite N]

Arquivo: data/extracao/<modelo>_<versao_prompt>.jsonl, uma linha por vaga
(chave_grupo de fct_vaga, texto do anúncio representante). Retoma de onde
parou: vaga com a mesma chave, o mesmo hash de texto, o mesmo modelo e a mesma
versão de prompt já gravada não é refeita. Erro também é gravado (situacao
'erro', com o motivo), para não virar "vaga sem requisitos".

Não escreve no DuckDB: a execução leva horas, e o DuckDB aceita um único
processo escrevendo; o dbt lê o JSONL.
"""
import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import ollama

from .esquema import validar
from .llm import MODELO, VERSAO_PROMPT, ErroExtracao, extrair
from .senioridade import senioridade_do_titulo


def caminho_saida(base: Path, modelo: str = MODELO, versao: str = VERSAO_PROMPT) -> Path:
    return base / f"{modelo.replace(':', '-')}_{versao}.jsonl"


def hash_texto(titulo: str, texto: str) -> str:
    return hashlib.sha256(f"{titulo}\n{texto}".encode("utf-8")).hexdigest()[:16]


def ja_feitas(arquivo: Path) -> set[tuple[str, str]]:
    """Vagas que não precisam ser refeitas. Erro não conta: é tentado de novo
    na próxima execução (a linha nova, mais recente, é a que o dbt usa).
    Ex.: em 16/12/2026 uma vaga voltou com prompt_eval_count vazio e, rodada
    de novo isolada, voltou normal; causa não verificada."""
    if not arquivo.exists():
        return set()
    feitas = set()
    with arquivo.open(encoding="utf-8") as f:
        for linha in f.read().split("\n"):
            if linha.strip():
                r = json.loads(linha)
                if r["situacao"] != "erro":
                    feitas.add((r["chave_grupo"], r["hash_texto"]))
    return feitas


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--limite", type=int)
    ap.add_argument("--saida", default="data/extracao")
    args = ap.parse_args(argv)

    con = duckdb.connect(args.db, read_only=True)
    vagas = con.sql(
        """
        select v.chave_grupo, a.titulo, coalesce(a.descricao_texto, '') as texto
        from main.fct_vaga v
        join main.int_vaga_unificada a on a.chave_vaga = v.chave_representante
        order by v.chave_grupo
        """
    ).fetchall()
    con.close()

    arquivo = caminho_saida(Path(args.saida))
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    feitas = ja_feitas(arquivo)
    pendentes = [(k, t, x) for k, t, x in vagas if (k, hash_texto(t, x)) not in feitas]
    if args.limite:
        pendentes = pendentes[: args.limite]
    print(f"{len(vagas)} vagas, {len(vagas) - len(pendentes)} já feitas, {len(pendentes)} nesta execução", flush=True)

    cliente = ollama.Client()
    inicio = time.monotonic()
    with arquivo.open("a", encoding="utf-8") as f:
        for i, (chave, titulo, texto) in enumerate(pendentes, 1):
            base = {
                "chave_grupo": chave,
                "hash_texto": hash_texto(titulo, texto),
                "modelo": MODELO,
                "versao_prompt": VERSAO_PROMPT,
                "senioridade": senioridade_do_titulo(titulo),
                "extraido_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            if len(texto.strip()) < 50:
                registro = {**base, "situacao": "sem_texto", "detalhe": f"descrição com {len(texto.strip())} caracteres"}
            else:
                try:
                    req, meta = extrair(titulo, texto, cliente=cliente)
                    registro = {**base, "situacao": "ok", **validar(req, texto), "meta": meta}
                except ErroExtracao as e:
                    registro = {**base, "situacao": "erro", "detalhe": str(e)}
                except ollama.ResponseError as e:
                    registro = {**base, "situacao": "erro", "detalhe": f"ollama: {e}"}
            f.write(json.dumps(registro, ensure_ascii=False) + "\n")
            f.flush()
            if i % 25 == 0 or i == len(pendentes):
                decorrido = time.monotonic() - inicio
                print(f"{i}/{len(pendentes)} em {decorrido / 60:.1f} min, faltam ~{decorrido / i * (len(pendentes) - i) / 3600:.1f} h", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

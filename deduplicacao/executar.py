"""Roda o agrupamento e grava o resultado no DuckDB, no schema `dedup`.

Uso: python -m deduplicacao.executar data/vagas.duckdb

Lê main.int_vaga_unificada (dbt) e grava:
- dedup.grupo_anuncio: chave_vaga -> chave_grupo, para TODOS os anúncios
  (anúncio fora das empresas em comum fica no próprio grupo);
- dedup.decisao_himalayas: uma linha por anúncio do Himalayas das empresas
  em comum, com a decisão e a evidência.
Depois rodar os marts do dbt que leem essas tabelas.
"""
import sys
from datetime import datetime, timezone

import duckdb

from .agrupamento import agrupar
from .pares import carregar


def executar(caminho_db: str) -> dict:
    con = duckdb.connect(caminho_db)
    try:
        anuncios = carregar(con)
        mapa, decisoes = agrupar(anuncios)
        todos = [k for (k,) in con.sql("select chave_vaga from main.int_vaga_unificada").fetchall()]
        faltando = set(mapa) - set(todos)
        if faltando:
            raise RuntimeError(f"{len(faltando)} chaves do agrupamento não estão em int_vaga_unificada")
        agora = datetime.now(timezone.utc)

        con.execute("create schema if not exists dedup")
        con.execute("begin")
        con.execute(
            "create or replace table dedup.grupo_anuncio "
            "(chave_vaga varchar primary key, chave_grupo varchar not null, executado_em timestamptz not null)"
        )
        con.executemany(
            "insert into dedup.grupo_anuncio values (?, ?, ?)",
            [(k, mapa.get(k, k), agora) for k in todos],
        )
        con.execute(
            """create or replace table dedup.decisao_himalayas (
                chave_h varchar primary key, empresa_slug varchar not null, decisao varchar not null,
                grupo_ats varchar, qtd_grupos_candidatos integer not null,
                melhor_nota_titulo double, melhor_nota_descricao double, executado_em timestamptz not null)"""
        )
        con.executemany(
            "insert into dedup.decisao_himalayas values (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (d["chave_h"], d["empresa_slug"], d["decisao"], d["grupo_ats"], d["qtd_grupos_candidatos"],
                 d["melhor_nota_titulo"], d["melhor_nota_descricao"], agora)
                for d in decisoes
            ],
        )
        con.execute("commit")
        return {
            "anuncios": len(todos),
            "grupos": len(set(mapa.get(k, k) for k in todos)),
            "decisoes": dict(sorted(__import__("collections").Counter(d["decisao"] for d in decisoes).items())),
        }
    finally:
        con.close()


if __name__ == "__main__":
    print(executar(sys.argv[1]))

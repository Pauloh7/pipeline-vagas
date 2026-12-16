"""Compara as decisões do agrupamento com os gabaritos rotulados à mão.

Uso: python -m deduplicacao.avaliar data/vagas.duckdb

gabarito.csv: amostra aleatória (semente 20261216) de anúncios do Himalayas
das empresas que estão nas duas fontes, sem os que eu tinha olhado ao
ajustar as regras. gabarito_dificil.csv: os casos que motivaram as regras.

Rótulos:
- mesma_vaga: acerto se o anúncio do Himalayas caiu no grupo do anúncio ATS rotulado;
- sem_par / sem_prova: o algoritmo não pode juntar a nenhum grupo;
- ambiguo: o algoritmo tem de devolver 'ambiguo' (não juntar e avisar);
- indeterminado: fica fora das contas.
"""
import csv
import sys
from collections import Counter
from pathlib import Path

import duckdb

from .agrupamento import agrupar
from .pares import carregar

PASTA = Path(__file__).parent
GABARITOS = {"aleatorio": PASTA / "gabarito.csv", "dificil": PASTA / "gabarito_dificil.csv"}


def ler(caminho: Path) -> list[dict]:
    with caminho.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def avaliar(mapa: dict, decisoes: list[dict], gabarito: list[dict]) -> dict:
    decisao_de = {d["chave_h"]: d["decisao"] for d in decisoes}
    c = Counter()
    erros = []
    for g in gabarito:
        h, rotulo = g["chave_h"], g["rotulo"]
        if rotulo == "indeterminado":
            c["indeterminado"] += 1
            continue
        if h not in decisao_de or (rotulo == "mesma_vaga" and g["chave_ats"] not in mapa):
            c["fora_dos_dados"] += 1
            erros.append((g["n"], "anúncio do gabarito não está mais nos dados", g["titulo_h"]))
            continue
        decisao = decisao_de[h]
        ligou = decisao == "mesma_vaga"
        if rotulo == "mesma_vaga":
            if ligou and mapa[h] == mapa[g["chave_ats"]]:
                c["vp"] += 1
            else:
                c["fn"] += 1
                if ligou:
                    c["fp"] += 1  # ligou, mas ao grupo errado
                erros.append((g["n"], "ligou ao grupo errado" if ligou else f"não ligou ({decisao})", g["titulo_h"]))
        elif rotulo in ("sem_par", "sem_prova"):
            if ligou:
                c["fp"] += 1
                erros.append((g["n"], f"ligou um anúncio rotulado {rotulo}", g["titulo_h"]))
            else:
                c["vn"] += 1
        elif rotulo == "ambiguo":
            if decisao == "ambiguo":
                c["ambiguo_ok"] += 1
            else:
                c["ambiguo_errado"] += 1
                if ligou:
                    c["fp"] += 1
                erros.append((g["n"], f"esperado ambiguo, veio {decisao}", g["titulo_h"]))
        else:
            raise ValueError(f"rótulo desconhecido no gabarito: {rotulo!r} (linha {g['n']})")
    precisao = c["vp"] / (c["vp"] + c["fp"]) if c["vp"] + c["fp"] else None
    revocacao = c["vp"] / (c["vp"] + c["fn"]) if c["vp"] + c["fn"] else None
    return {"contagem": dict(c), "precisao": precisao, "revocacao": revocacao, "erros": erros}


def main():
    con = duckdb.connect(sys.argv[1], read_only=True)
    mapa, decisoes = agrupar(carregar(con))
    falhou = False
    for nome, caminho in GABARITOS.items():
        gabarito = ler(caminho)
        r = avaliar(mapa, decisoes, gabarito)
        print(f"[{nome}] {len(gabarito)} anúncios {dict(Counter(g['rotulo'] for g in gabarito))}")
        print(f"   contagem: {r['contagem']}")
        print(f"   precisão: {r['precisao']}  revocação: {r['revocacao']}")
        for e in r["erros"]:
            print("   erro:", e)
        falhou |= bool(r["erros"])
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main())

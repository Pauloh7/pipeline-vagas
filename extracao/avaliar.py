"""Mede a extração contra gabaritos rotulados à mão.

Uso: python -m extracao.avaliar data/vagas.duckdb extracao/gabarito_ajuste.json [ollama|claude]

Habilidade do gabarito encontrada = algum item aceito (depois da checagem de
evidência) com o mesmo nome normalizado, ou que contém o nome como palavras
inteiras ("Excel/Sheets" encontra "Excel" e "Sheets").
Precisão = itens aceitos que correspondem a alguma habilidade do gabarito.
"""
import json
import re
import sys
import unicodedata

import duckdb

from .esquema import validar
from .llm import MODELO, ErroExtracao, extrair
from .senioridade import senioridade_do_titulo


def _tokens(s: str) -> list[str]:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9#+]+", s)


def corresponde(item: str, gabarito: str) -> bool:
    ti, tg = _tokens(item), _tokens(gabarito)
    if not ti or not tg:
        return False
    if ti == tg:
        return True
    n = len(tg)
    return any(ti[i : i + n] == tg for i in range(len(ti) - n + 1))


def avaliar_uma(resultado: dict, gab: dict, titulo: str) -> dict:
    itens = [h["habilidade"] for h in resultado["habilidades"]]
    encontradas = [g for g in gab["habilidades"] if any(corresponde(i, g) for i in itens)]
    certos = [i for i in itens if any(corresponde(i, g) for g in gab["habilidades"])]
    return {
        "gabarito": len(gab["habilidades"]),
        "encontradas": len(encontradas),
        "itens": len(itens),
        "itens_certos": len(certos),
        "itens_errados": [i for i in itens if i not in certos],
        "faltaram": [g for g in gab["habilidades"] if g not in encontradas],
        "anos_ok": resultado["anos_experiencia_min"] == gab["anos_experiencia_min"],
        "senioridade_ok": senioridade_do_titulo(titulo) == gab["senioridade"],
    }


def main():
    caminho_db, caminho_gab = sys.argv[1], sys.argv[2]
    provedor = sys.argv[3] if len(sys.argv) > 3 else "ollama"
    if provedor == "claude":
        from .claude import extrair as extrair_provedor
    else:
        extrair_provedor = extrair
    custo = 0.0
    gabarito = json.load(open(caminho_gab, encoding="utf-8"))
    con = duckdb.connect(caminho_db, read_only=True)
    tot = {"gabarito": 0, "encontradas": 0, "itens": 0, "itens_certos": 0, "anos_ok": 0, "senioridade_ok": 0, "erros": 0}
    for g in gabarito:
        titulo, texto = con.sql(
            "select a.titulo, a.descricao_texto from main.fct_vaga v join main.int_vaga_unificada a "
            "on a.chave_vaga = v.chave_representante where v.chave_grupo = ?", params=[g["chave_grupo"]]
        ).fetchall()[0]
        try:
            req, meta = extrair_provedor(titulo, texto)
            custo += meta.get("custo_usd") or 0
        except ErroExtracao as e:
            tot["erros"] += 1
            print(f"ERRO {g['titulo']}: {e}")
            continue
        r = avaliar_uma(validar(req, texto), g, titulo)
        for k in ("gabarito", "encontradas", "itens", "itens_certos"):
            tot[k] += r[k]
        tot["anos_ok"] += r["anos_ok"]
        tot["senioridade_ok"] += r["senioridade_ok"]
        print(f"{g['titulo'][:34]:34s} cobertura {r['encontradas']}/{r['gabarito']}  precisão {r['itens_certos']}/{r['itens']}"
              f"  anos {'ok' if r['anos_ok'] else 'X'}  sen {'ok' if r['senioridade_ok'] else 'X'}")
        print(f"     faltaram: {r['faltaram']}")
        print(f"     errados : {r['itens_errados']}")
    n = len(gabarito)
    print(f"\nTOTAL cobertura {tot['encontradas']}/{tot['gabarito']} = {tot['encontradas'] / tot['gabarito']:.2f}"
          f" | precisão {tot['itens_certos']}/{tot['itens']} = {tot['itens_certos'] / max(1, tot['itens']):.2f}"
          f" | anos {tot['anos_ok']}/{n} | senioridade {tot['senioridade_ok']}/{n} | erros {tot['erros']}"
          f" | custo US$ {custo:.4f}")


if __name__ == "__main__":
    main()

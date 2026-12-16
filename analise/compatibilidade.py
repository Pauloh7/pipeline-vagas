"""Cruza o perfil (perfil/perfil.json, fora do git) com as vagas extraídas. Sem custo: só DuckDB.

Uso: python -m analise.compatibilidade data/vagas.duckdb perfil/perfil.json data/analise/compatibilidade.json

Nota da vaga (0 a 1) = peso das habilidades da vaga que o perfil tem / (peso de
todas as habilidades da vaga + SUAVIZACAO); "cobertura" é a mesma razão sem a
suavização. Idiomas ficam fora da conta (só aparecem como falta). Peso = raridade entre empresas, log(E / empresas
que pedem), vezes 1 se obrigatória e 0,5 se desejável. "English" (398
empresas) pesa pouco; "curl_cffi" pesa muito.

Casamento perfil x vaga: mesma grafia normalizada e mesmos sinônimos do dbt
(seed habilidade_alias), ou a habilidade do perfil aparecer como palavras
inteiras dentro da da vaga ("Python" casa "Python scripting"; "SQL" não casa "NoSQL").

Elegibilidade de local:
- brasil: Himalayas lista o Brasil entre os países, ou a vaga é no Brasil;
- remoto_pais_nao_informado: remota sem país conhecido;
- fora: país conhecido e diferente do Brasil.
"""
import csv
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent.parent
PAISES_BRASIL = {"BR", "Brazil", "Brasil"}
# Suavização: a nota é peso_que_tem / (peso_total + SUAVIZACAO). Sem ela, uma vaga
# com 3 habilidades genéricas, das quais o perfil tem 2, ficava acima de vagas de
# engenharia de dados com 12 em comum (visto em 16/12/2026).
SUAVIZACAO = 8.0
# Idiomas não contam a favor: são requisito de quase toda vaga e não dizem se a vaga é da área.
# Na lista principal só entram vagas com pelo menos isto de habilidades em comum.
MIN_EM_COMUM = 3
# Habilidades do foco atual do currículo (aquisição de dados), para a seção à parte.
FOCO = {"webscraping", "scraping", "crawling", "crawlers", "datascraping", "webcrawling", "selenium",
        "beautifulsoup", "scrapy", "playwright", "puppeteer", "dataacquisition", "dataextraction"}
IDIOMAS = {"english", "portuguese", "spanish", "german", "french", "ingles", "portugues"}


def grafia(nome: str) -> str:
    t = unicodedata.normalize("NFKD", (nome or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9+#]", "", t)


def palavras(nome: str) -> list[str]:
    t = unicodedata.normalize("NFKD", (nome or "").lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9+#]+", t)


def carregar_alias() -> dict[str, str]:
    with open(RAIZ / "armazem" / "seeds" / "habilidade_alias.csv", encoding="utf-8") as f:
        return {r["grafia"]: grafia(r["canonico"]) for r in csv.DictReader(f)}


class Perfil:
    def __init__(self, nomes: list[str], alias: dict[str, str]):
        self.chaves = {alias.get(grafia(n), grafia(n)) for n in nomes}
        self.seqs = [palavras(n) for n in nomes if palavras(n)]

    def tem(self, chave_texto: str, nome: str) -> bool:
        if chave_texto in self.chaves:
            return True
        p = palavras(nome)
        return any(p[i : i + len(s)] == s for s in self.seqs for i in range(len(p) - len(s) + 1))


def elegibilidade_local(fonte: str, pais: str | None, locais: list | None, modalidade: str) -> str:
    if fonte == "himalayas":
        lista = [x.strip() for l in (locais or []) for x in (l or "").split(";")]
        if any(x in PAISES_BRASIL for x in lista):
            return "brasil"
        return "remoto_pais_nao_informado" if not any(lista) else "fora"
    if pais in PAISES_BRASIL:
        return "brasil"
    if not pais and modalidade == "remoto":
        return "remoto_pais_nao_informado"
    return "fora"


def main(db: str, caminho_perfil: str, saida: str) -> dict:
    perfil_json = json.loads(Path(caminho_perfil).read_text(encoding="utf-8"))
    alias = carregar_alias()
    perfil = Perfil(perfil_json["habilidades"], alias)
    projeto = Perfil(perfil_json.get("habilidades_projeto", []), alias)
    aceitas = set(perfil_json["senioridades_aceitas"])
    anos_max = perfil_json["anos_experiencia"]

    con = duckdb.connect(db, read_only=True)
    total_empresas = con.sql("select count(distinct chave_empresa) from main.fct_vaga").fetchall()[0][0]
    peso_hab = {k: math.log(total_empresas / max(1, e)) for k, e in
                con.sql("select chave_texto_n, qtd from (select nome_normalizado as chave_texto_n, qtd_empresas as qtd from main.dim_habilidade)").fetchall()}
    nome_hab = dict(con.sql("select nome_normalizado, nome_exibicao from main.dim_habilidade").fetchall())
    vagas = con.sql(
        """
        select v.chave_grupo, v.titulo, coalesce(e.empresa_nome, e.empresa_slug) as empresa, v.fonte_representante,
               v.fontes, v.pais_texto, v.locais, v.modalidade, v.tipo_emprego, v.salario_min, v.salario_max, v.moeda,
               v.periodo_salario, v.url_representante, v.primeira_publicacao_em, r.senioridade, r.anos_experiencia_min
        from main.fct_vaga v
        join main.dim_empresa e using (chave_empresa)
        join main.fct_requisito_vaga r using (chave_grupo)
        where r.situacao = 'ok'
        """
    ).fetchall()
    habs = defaultdict(list)
    for k, chave_texto, nome, obrig in con.sql(
        "select chave_grupo, chave_texto, coalesce(nome_canonico, nome_original), obrigatoria from main.brg_vaga_habilidade"
    ).fetchall():
        habs[k].append((chave_texto, nome, obrig))
    con.close()

    resultado = []
    for (k, titulo, empresa, fonte, fontes, pais, locais, modalidade, tipo, smin, smax, moeda, periodo,
         url, publicado, senioridade, anos) in vagas:
        itens = habs.get(k, [])
        if len(itens) < 3:
            continue
        tem, falta_obrig, falta_desej, falta_projeto = [], [], [], []
        soma = soma_tem = 0.0
        for chave_texto, nome, obrig in itens:
            w = peso_hab.get(chave_texto, math.log(total_empresas)) * (1.0 if obrig else 0.5)
            soma += w
            if chave_texto in IDIOMAS:
                if not perfil.tem(chave_texto, nome):
                    (falta_obrig if obrig else falta_desej).append(nome)
                continue
            if perfil.tem(chave_texto, nome):
                tem.append(nome)
                soma_tem += w
            else:
                (falta_obrig if obrig else falta_desej).append(nome)
                if projeto.tem(chave_texto, nome):
                    falta_projeto.append(nome)
        local = elegibilidade_local(fonte, pais, locais, modalidade)
        foco = any(c in FOCO for c, _, _ in itens)
        resultado.append({
            "id": k, "titulo": titulo, "empresa": empresa, "fontes": fontes, "url": url,
            "local": local, "pais": pais, "locais": (locais or [])[:3], "modalidade": modalidade, "tipo_emprego": tipo,
            "salario": None if smin is None and smax is None else {"min": smin, "max": smax, "moeda": moeda, "periodo": periodo},
            "publicado": publicado.date().isoformat() if publicado else None,
            "senioridade": senioridade, "senioridade_ok": senioridade in aceitas,
            "anos_min": anos, "anos_ok": anos is None or anos <= anos_max,
            "nota": round(soma_tem / (soma + SUAVIZACAO), 3) if soma else 0.0,
            "cobertura": round(soma_tem / soma, 3) if soma else 0.0,
            "foco_scraping": foco,
            "tem": tem, "falta_obrigatoria": falta_obrig, "falta_desejavel": falta_desej, "falta_coberta_pelo_projeto": falta_projeto,
        })

    resultado.sort(key=lambda r: -r["nota"])
    elegiveis_todas = [r for r in resultado if r["local"] != "fora" and r["senioridade_ok"] and r["anos_ok"]]
    elegiveis = [r for r in elegiveis_todas if len(r["tem"]) >= MIN_EM_COMUM]

    # lacunas: habilidades obrigatórias que faltam nas 300 vagas elegíveis de maior nota
    base = elegiveis[:300]
    lacuna_vagas, lacuna_empresas = Counter(), defaultdict(set)
    for r in base:
        for n in set(r["falta_obrigatoria"]):
            lacuna_vagas[n] += 1
            lacuna_empresas[n].add(r["empresa"])
    lacunas = [{"habilidade": n, "vagas": c, "empresas": len(lacuna_empresas[n]),
                "coberta_pelo_projeto": projeto.tem(grafia(n), n)}
               for n, c in sorted(lacuna_vagas.items(), key=lambda kv: (-len(lacuna_empresas[kv[0]]), -kv[1]))[:40]]

    saida_p = Path(saida)
    saida_p.parent.mkdir(parents=True, exist_ok=True)
    dados = {
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "perfil": {"titulo": perfil_json["titulo"], "anos": anos_max, "busca": perfil_json["busca"],
                   "habilidades": perfil_json["habilidades"], "habilidades_projeto": perfil_json.get("habilidades_projeto", [])},
        "totais": {"vagas_com_requisitos": len(vagas), "avaliadas": len(resultado),
                   "elegiveis_local_senioridade_anos": len(elegiveis_todas), "elegiveis": len(elegiveis),
                   "min_em_comum": MIN_EM_COMUM,
                   "por_local": dict(Counter(r["local"] for r in resultado))},
        "vagas": elegiveis[:800],
        # vagas que pedem scraping/crawling, em qualquer local e senioridade (base tem poucas)
        "vagas_scraping": [r for r in resultado if r["foco_scraping"]],
        "lacunas": lacunas,
    }
    saida_p.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    return dados["totais"]


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:4]), ensure_ascii=False))

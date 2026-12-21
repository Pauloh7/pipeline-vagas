"""Vagas de empresas brasileiras, de empresas que vendem scraping e de repositórios de vagas no GitHub. Sem custo.

Uso: python -m analise.busca_ampla data/vagas.duckdb perfil/perfil.json data/analise/busca_ampla.json

Greenhouse: API pública do quadro de vagas, boards-api.greenhouse.io/v1/boards/{empresa}/jobs.
GitHub: issues abertas dos repositórios de vagas (uma issue = uma vaga), pela API do GitHub.
A Gupy ficou de fora: os termos de uso (versão de 01/07/2026) proíbem "agregar, copiar ou
duplicar partes do Gupy Recrutamento e Seleção, incluindo oportunidades de trabalho expiradas".

Sem extração por modelo: habilidades do perfil procuradas como palavras inteiras no texto.
Nota = soma do peso das habilidades em comum (raridade entre empresas, da dim_habilidade);
serve para ordenar, não é comparável com a nota da extração.
"""
import html
import json
import math
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import duckdb

from .busca_foco import em_comum
from .compatibilidade import carregar_alias, grafia

UA = {"User-Agent": "pipeline-vagas/0.1 (projeto pessoal)", "Accept": "application/json"}

# Conferidos em 16/12/2026: todos responderam com vagas (quantidade daquele dia).
GREENHOUSE = {
    "arco": "Arco Educação", "btgpactual": "BTG Pactual", "stone": "Stone", "c6bank": "C6 Bank",
    "xpinc": "XP Inc.", "quintoandar": "QuintoAndar", "inter": "Inter", "gympass": "Wellhub (Gympass)",
    "ebanx": "EBANX", "vtex": "VTEX", "jusbrasil": "Jusbrasil", "wildlifestudios": "Wildlife Studios",
    "blip": "Blip", "rdstation": "RD Station", "mobiauto": "Mobiauto",
    "zenrows": "ZenRows", "fingerprint": "Fingerprint",
}
# Empresas brasileiras ou da América Latina que usam outros ATS (conferido pelo local das vagas em 16/12/2026).
ASHBY = {"nubank": "Nubank", "belvo": "Belvo", "apify": "Apify", "exa": "Exa", "firecrawl": "Firecrawl", "HUMAN": "HUMAN Security"}
LEVER = {"kavak": "Kavak"}
# Achadas pelos links da página de carreiras de cada empresa (16/12/2026). SmartRecruiters: só vagas no
# Brasil, e o detalhe (com a descrição) só das vagas com título da área, para fazer poucas chamadas.
SMARTRECRUITERS = {"Experian": "Serasa Experian"}
WORKABLE = {"bigdatacorp": "BigDataCorp", "zyte": "Zyte"}
# Empresas que vendem scraping, proxies ou busca na web (não são brasileiras): ZenRows (Greenhouse), Apify, Exa e
# Firecrawl (Ashby), Zyte (Workable). Conferidas em 21/12/2026, todas com vagas abertas e nenhuma no Brasil; entram
# para avisar quando abrirem uma vaga remota que aceite o país. Empresas de anti-bot (21/12/2026): Fingerprint
# (Greenhouse; o texto das vagas diz que contrata remoto "from almost any country") e HUMAN Security (Ashby).
# Fora: Neoway usa a Gupy (termos proíbem agregar); Semantix usa a InHire, que não tem API pública
# documentada. Escavador, Digesto, Idwall, Infosimples, Webmotors, Turivius, Datarisk, Unico e
# ClearSale: o HTML das páginas de carreira não mostrou a plataforma (ou bloqueou o acesso).
# Repositórios com atividade em 2026; issues mais velhas que JANELA_DIAS ficam de fora.
GITHUB = ["backend-br/vagas", "soujava/vagas-java", "frontendbr/vagas", "CocoaHeadsBrasil/vagas", "datascience-br/vagas"]
JANELA_DIAS = 120
AREA = re.compile(r"dados|data\b|python|back.?end|engenheir|engineer|develop|desenvolv|scrap|crawl|automa|software|etl|"
                  r"reverse engineer|anti.?bot|bot detection|"
                  r"analytics|plataforma|platform|devops|sre|cloud|integra", re.I)


def _get(url: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _texto(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(s or ""))).strip()


def greenhouse() -> tuple[list[dict], dict]:
    vagas, status = [], {}
    for token, nome in GREENHOUSE.items():
        try:
            d = _get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true")
        except urllib.error.HTTPError as e:
            status[token] = f"erro HTTP {e.code}"
            continue
        jobs = d.get("jobs")
        if not isinstance(jobs, list):
            status[token] = "erro: resposta sem lista 'jobs'"
            continue
        status[token] = len(jobs)
        for j in jobs:
            vagas.append({
                "fonte": "greenhouse", "empresa": nome, "titulo": j.get("title", ""),
                "local": (j.get("location") or {}).get("name") or "", "url": j.get("absolute_url"),
                "data": (j.get("updated_at") or "")[:10], "texto": _texto(j.get("content")),
            })
        time.sleep(0.5)
    return vagas, status


def outros_ats() -> tuple[list[dict], dict]:
    vagas, status = [], {}
    for token, nome in ASHBY.items():
        try:
            jobs = _get(f"https://api.ashbyhq.com/posting-api/job-board/{token}")["jobs"]
        except (urllib.error.HTTPError, KeyError) as e:
            status[token] = f"erro: {e}"
            continue
        status[token] = len(jobs)
        for j in jobs:
            vagas.append({"fonte": "ashby", "empresa": nome, "titulo": j.get("title", ""), "local": j.get("location") or "",
                          "url": j.get("jobUrl"), "data": (j.get("publishedAt") or "")[:10],
                          "texto": _texto(j.get("descriptionHtml") or j.get("descriptionPlain"))})
    for token, nome in LEVER.items():
        try:
            jobs = _get(f"https://api.lever.co/v0/postings/{token}?mode=json")
        except urllib.error.HTTPError as e:
            status[token] = f"erro HTTP {e.code}"
            continue
        status[token] = len(jobs)
        for j in jobs:
            texto = (j.get("description") or "") + " " + " ".join((l.get("content") or "") for l in j.get("lists") or [])
            vagas.append({"fonte": "lever", "empresa": nome, "titulo": j.get("text", ""),
                          "local": (j.get("categories") or {}).get("location") or "", "url": j.get("hostedUrl"),
                          "data": datetime.fromtimestamp(j["createdAt"] / 1000, timezone.utc).date().isoformat() if j.get("createdAt") else "",
                          "texto": _texto(texto)})
    for token, nome in SMARTRECRUITERS.items():
        lista, offset = [], 0
        try:
            while True:
                d = _get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings?country=br&limit=100&offset={offset}")
                lista += d.get("content", [])
                offset += 100
                if offset >= d.get("totalFound", 0) or not d.get("content"):
                    break
            if len(lista) != d.get("totalFound"):
                status[token] = f"erro: lidas {len(lista)} de {d.get('totalFound')}"
        except urllib.error.HTTPError as e:
            status[token] = f"erro HTTP {e.code}"
            continue
        status.setdefault(token, len(lista))
        for p in lista:
            texto, url = "", f"https://jobs.smartrecruiters.com/{token}/{p['id']}"
            if AREA.search(p.get("name", "")):
                try:
                    det = _get(p["ref"])
                    secoes = (det.get("jobAd") or {}).get("sections", {})
                    texto = " ".join(_texto((secoes.get(k) or {}).get("text")) for k in ("jobDescription", "qualifications"))
                    url = det.get("postingUrl") or url
                    time.sleep(0.2)
                except urllib.error.HTTPError:
                    pass
            loc = p.get("location") or {}
            vagas.append({"fonte": "smartrecruiters", "empresa": nome, "titulo": p.get("name", ""),
                          "local": ", ".join(x for x in [loc.get("city"), "remoto" if loc.get("remote") else "", "híbrido" if loc.get("hybrid") else ""] if x),
                          "url": url, "data": (p.get("releasedDate") or "")[:10], "texto": texto})
    for token, nome in WORKABLE.items():
        try:
            jobs = _get(f"https://apply.workable.com/api/v1/widget/accounts/{token}?details=true").get("jobs", [])
        except urllib.error.HTTPError as e:
            status[token] = f"erro HTTP {e.code}"
            continue
        status[token] = len(jobs)
        for j in jobs:
            vagas.append({"fonte": "workable", "empresa": nome, "titulo": j.get("title", ""),
                          "local": ", ".join(x for x in [j.get("city"), j.get("country"), "remoto" if j.get("telecommuting") else ""] if x),
                          "url": j.get("url"), "data": j.get("published_on") or "", "texto": _texto(j.get("description"))})
    return vagas, status


def github() -> tuple[list[dict], dict]:
    vagas, status = [], {}
    limite = datetime.now(timezone.utc) - timedelta(days=JANELA_DIAS)
    for repo in GITHUB:
        lidas, pagina = 0, 1
        while True:
            try:
                d = _get(f"https://api.github.com/repos/{repo}/issues?state=open&sort=created&direction=desc&per_page=100&page={pagina}")
            except urllib.error.HTTPError as e:
                status[repo] = f"erro HTTP {e.code}"
                break
            if not isinstance(d, list):
                status[repo] = "erro: resposta não é lista"
                break
            novas = [i for i in d if "pull_request" not in i and i["created_at"] >= limite.isoformat()[:19]]
            for i in novas:
                rotulos = [l["name"] for l in i.get("labels", [])]
                vagas.append({
                    "fonte": "github", "empresa": repo, "titulo": i["title"],
                    "local": ", ".join(rotulos), "url": i["html_url"], "data": i["created_at"][:10],
                    "texto": _texto(i.get("body")) + " " + i["title"],
                })
            lidas += len(novas)
            # ordenado por criação: quando uma página já tem issue velha, as seguintes também têm
            if len(d) < 100 or len(novas) < len([i for i in d if "pull_request" not in i]):
                break
            pagina += 1
            time.sleep(0.5)
        status.setdefault(repo, lidas)
    return vagas, status


def main(db: str, caminho_perfil: str, saida: str) -> dict:
    perfil = json.loads(Path(caminho_perfil).read_text(encoding="utf-8"))
    alias = carregar_alias()
    con = duckdb.connect(db, read_only=True)
    total_empresas = con.sql("select count(distinct chave_empresa) from main.fct_vaga").fetchall()[0][0]
    empresas_por_hab = dict(con.sql("select nome_normalizado, qtd_empresas from main.dim_habilidade").fetchall())
    con.close()

    def peso(h: str) -> float:
        g = alias.get(grafia(h), grafia(h))
        return math.log(total_empresas / max(1, empresas_por_hab.get(g, 1)))

    # Idiomas não contam a favor (como em compatibilidade.py). Palavras do perfil que também são
    # inglês comum ("feature requests", "monitoring") dão falso positivo quando procuradas no texto.
    idiomas = {"English", "Portuguese", "Requests", "monitoring", "mentoring", "code review", "proxies", "documentation"}
    vg, st_gh = greenhouse()
    vo, st_outros = outros_ats()
    st_gh.update(st_outros)
    vh, st_git = github()
    vagas = []
    for v in vg + vo + vh:
        comuns = [h for h in em_comum(perfil["habilidades"], v["texto"].lower()) if h not in idiomas]
        vagas.append({**{k: v[k] for k in ("fonte", "empresa", "titulo", "local", "url", "data")},
                      "da_area": bool(AREA.search(v["titulo"])), "em_comum": comuns,
                      "nota": round(sum(peso(h) for h in comuns), 1)})
    vagas.sort(key=lambda r: -r["nota"])
    dados = {"buscado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "status": {"greenhouse": st_gh, "github": st_git}, "janela_github_dias": JANELA_DIAS, "vagas": vagas}
    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    Path(saida).write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    return {"greenhouse": st_gh, "github": st_git, "vagas": len(vagas), "da_area": sum(r["da_area"] for r in vagas)}


if __name__ == "__main__":
    print(json.dumps(main(*sys.argv[1:4]), ensure_ascii=False, indent=1))

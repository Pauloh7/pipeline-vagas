"""Vagas de scraping/crawling buscadas direto no Himalayas, sem LLM e sem custo.

Uso: python -m analise.busca_foco perfil/perfil.json data/analise/foco_himalayas.json

A base coletada (boards de 18 empresas + feed do Himalayas) quase não tem vagas
de aquisição de dados: em 16/12/2026, nenhuma das 39 que pedem scraping tinha
scraping no título. Aqui a busca usa o parâmetro q da API de busca do Himalayas
e fica com as vagas cujo título é da área. Habilidades em comum = habilidades do
perfil que aparecem como palavras inteiras no texto da vaga (sem extração por modelo).
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TERMOS = [
    "web scraping", "scraping", "web crawling", "crawler", "data acquisition engineer", "data extraction engineer",
    "reverse engineer anti-bot",
]
TITULO_DA_AREA = re.compile(
    r"scrap|crawl|data acquisition|aquisi[cç][aã]o de dados|web data|data extraction|anti.?bot|bot (detection|mitigation)", re.I
)
ENGENHARIA_REVERSA = re.compile(r"reverse engineer", re.I)
"""Título que só conta quando o texto da vaga é de scraping: sozinho, também é vaga de malware ou de hardware."""
TEXTO_DA_AREA = re.compile(r"scrap|crawl|anti.?bot|bot detection|web data", re.I)
URL = "https://himalayas.app/jobs/api/search?"


def _get(params: dict) -> dict:
    req = urllib.request.Request(URL + urllib.parse.urlencode(params), headers={"User-Agent": "pipeline-vagas/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def buscar() -> tuple[dict, dict]:
    vagas, totais = {}, {}
    for termo in TERMOS:
        pagina, lidos = 1, 0
        while True:
            d = _get({"q": termo, "page": pagina})
            if "jobs" not in d or "totalCount" not in d:
                raise RuntimeError(f"resposta inesperada para {termo!r}: {str(d)[:200]}")
            for j in d["jobs"]:
                vagas.setdefault(j["guid"], j)
            lidos += len(d["jobs"])
            if not d["jobs"] or lidos >= d["totalCount"] or pagina >= 15:
                break
            pagina += 1
            time.sleep(1)
        totais[termo] = {"total": d["totalCount"], "lidos": lidos}
    return vagas, totais


def _texto(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).lower()


def em_comum(habilidades: list[str], texto: str) -> list[str]:
    achadas = []
    for h in habilidades:
        if re.search(rf"(?<![\w]){re.escape(h.lower())}(?![\w])", texto):
            achadas.append(h)
    return achadas


def main(caminho_perfil: str, saida: str) -> dict:
    perfil = json.loads(Path(caminho_perfil).read_text(encoding="utf-8"))
    vagas, totais = buscar()
    idiomas = {"English", "Portuguese"}
    lista = []
    for j in vagas.values():
        texto = _texto(j.get("description"))
        reversa = ENGENHARIA_REVERSA.search(j["title"]) and TEXTO_DA_AREA.search(texto)
        if not (TITULO_DA_AREA.search(j["title"]) or reversa):
            continue
        paises = j.get("locationRestrictions") or []
        lista.append({
            "titulo": j["title"], "empresa": j["companyName"], "url": j["applicationLink"].split("?")[0],
            "paises": paises, "aceita_brasil": "Brazil" in paises or not paises,
            "senioridade": j.get("seniority") or [], "tipo": j.get("employmentType"),
            "publicado": datetime.fromtimestamp(j["pubDate"], timezone.utc).date().isoformat() if j.get("pubDate") else None,
            "salario": None if j.get("minSalary") is None and j.get("maxSalary") is None else
                       {"min": j.get("minSalary"), "max": j.get("maxSalary"), "moeda": j.get("currency"), "periodo": j.get("salaryPeriod")},
            "em_comum": [h for h in em_comum(perfil["habilidades"], texto) if h not in idiomas],
        })
    lista.sort(key=lambda r: (not r["aceita_brasil"], -len(r["em_comum"])))
    dados = {"buscado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "termos": totais,
             "vagas_distintas": len(vagas), "vagas": lista}
    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    Path(saida).write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    return {"vagas_distintas": len(vagas), "da_area": len(lista), "aceitam_brasil": sum(r["aceita_brasil"] for r in lista)}


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], sys.argv[2]), ensure_ascii=False))

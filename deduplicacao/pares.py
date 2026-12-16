"""Pares candidatos entre o Himalayas e os ATS (Ashby/Lever), com as medidas de semelhança.

Bloqueio: só compara anúncios da mesma empresa (empresa_slug). Dentro de um
ATS não há deduplicação: dois anúncios do mesmo board são anúncios
diferentes da empresa, mesmo com título igual (ex.: um por país).
"""
import re
import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz

from .paises import para_iso2

# Enfeites que o Himalayas acrescenta ao título e que não existem no ATS
# (vistos na mercor em 16/12/2026: "HR Specialist - Fully Remote | Up to $65/hr").
_ENFEITES = [
    r"\|\s*up\s*to\s*\$?[\d.,]+\s*k?\s*(/\s*(hr|hour|h|year|yr))?",
    r"\|\s*upto\s*\$?[\d.,]+\s*k?\s*(/\s*(hr|hour|h|year|yr))?",
    r"-\s*fully\s+remote\b",
    r"\(m\s*/\s*[wf]\s*/\s*d\)",
]
# Título do Himalayas cortado (visto na tsmg): só vale prefixo com tamanho mínimo.
TAMANHO_MIN_PREFIXO = 40


def normalizar_titulo(titulo: str | None) -> str:
    t = unicodedata.normalize("NFKD", titulo or "").encode("ascii", "ignore").decode().lower()
    for padrao in _ENFEITES:
        t = re.sub(padrao, " ", t)
    return " ".join(re.findall(r"[a-z0-9]+", t))


# Modos que contam como mesmo título. 'aproximado' é só informativo: a nota
# fuzzy passa de 0,9 entre "... with Chinese language" e "... with Danish
# language" (tsmg), em que a palavra diferente é justamente a que distingue a vaga.
MODOS_MESMO_TITULO = {"igual", "prefixo", "contido"}
PALAVRAS_EXTRAS_MAX = 1
PALAVRAS_MIN_CONTIDO = 3


def semelhanca_titulo(titulo_h: str, titulo_a: str) -> tuple[float, str]:
    """Devolve (nota 0-1, como casou).

    igual: normalizados iguais. prefixo: o do Himalayas é o começo do outro
    (o Himalayas corta títulos longos). contido: as palavras de um estão todas
    no outro, que tem no máximo PALAVRAS_EXTRAS_MAX a mais ("Staff Software
    Engineer" x "Senior/Staff Software Engineer", zoox).
    """
    h, a = normalizar_titulo(titulo_h), normalizar_titulo(titulo_a)
    if not h or not a:
        return 0.0, "vazio"
    if h == a:
        return 1.0, "igual"
    if len(h) >= TAMANHO_MIN_PREFIXO and a.startswith(h):
        return 1.0, "prefixo"
    th, ta = h.split(), a.split()
    menor, maior = (th, ta) if len(th) <= len(ta) else (ta, th)
    if (
        len(set(menor)) >= PALAVRAS_MIN_CONTIDO
        and set(menor) <= set(maior)
        and len(maior) - len(menor) <= PALAVRAS_EXTRAS_MAX
    ):
        return round(len(menor) / len(maior), 4), "contido"
    return fuzz.token_sort_ratio(h, a) / 100, "aproximado"


def shingles(texto: str | None, k: int = 5) -> frozenset:
    tokens = re.findall(r"[a-z0-9]+", (texto or "").lower())
    return frozenset(" ".join(tokens[i : i + k]) for i in range(max(len(tokens) - k + 1, 0)))


def jaccard(a: frozenset, b: frozenset) -> float | None:
    """None quando um dos lados não tem texto: sem descrição não é 'diferente'."""
    if not a or not b:
        return None
    return len(a & b) / len(a | b)


SHINGLES_MIN_SOBREPOSICAO = 10


def sobreposicao(a: frozenset, b: frozenset) -> float | None:
    """|A∩B| / min(|A|,|B|): o texto menor está contido no maior.

    Para Himalayas x ATS, em que um dos lados às vezes acrescenta ou corta
    trechos (tsmg "Junior Recruiter with French": os 28 trechos do Lever estão
    nos 32 do Himalayas; Jaccard 0,875). None se algum lado não tem texto ou o
    menor tem menos de SHINGLES_MIN_SOBREPOSICAO trechos.
    """
    if not a or not b or min(len(a), len(b)) < SHINGLES_MIN_SOBREPOSICAO:
        return None
    return len(a & b) / min(len(a), len(b))


def paises_himalayas(local_texto: str | None) -> frozenset:
    return frozenset(p for p in (para_iso2(x) for x in (local_texto or "").split(";")) if p)


def pais_ats(pais_texto: str | None) -> str | None:
    return para_iso2(pais_texto)


def compatibilidade_pais(paises_h: frozenset, pais_a: str | None) -> str:
    if not paises_h or not pais_a:
        return "desconhecido"
    return "compativel" if pais_a in paises_h else "conflito"


@dataclass(frozen=True)
class Anuncio:
    chave_vaga: str
    fonte: str
    empresa_slug: str
    titulo: str
    local_texto: str | None
    pais_texto: str | None
    descricao: frozenset


def carregar(con) -> list[Anuncio]:
    linhas = con.sql(
        """
        select chave_vaga, fonte, empresa_slug, titulo, local_texto, pais_texto, descricao_texto
        from main.int_vaga_unificada
        where empresa_slug in (select empresa_slug from main.dim_empresa where len(fontes) > 1)
        order by chave_vaga
        """
    ).fetchall()
    return [Anuncio(c, f, e, t, l, p, shingles(d)) for c, f, e, t, l, p, d in linhas]


def pares_candidatos(anuncios: list[Anuncio], nota_titulo_min: float = 0.6):
    """Todo par (Himalayas, ATS) da mesma empresa com título minimamente parecido."""
    por_empresa: dict[str, dict[str, list[Anuncio]]] = {}
    for a in anuncios:
        lado = "h" if a.fonte == "himalayas" else "ats"
        por_empresa.setdefault(a.empresa_slug, {"h": [], "ats": []})[lado].append(a)

    for empresa, grupos in sorted(por_empresa.items()):
        for h in grupos["h"]:
            ph = paises_himalayas(h.local_texto)
            for a in grupos["ats"]:
                nota, modo = semelhanca_titulo(h.titulo, a.titulo)
                if nota < nota_titulo_min:
                    continue
                pa = pais_ats(a.pais_texto)
                yield {
                    "empresa_slug": empresa,
                    "chave_h": h.chave_vaga,
                    "chave_ats": a.chave_vaga,
                    "fonte_ats": a.fonte,
                    "titulo_h": h.titulo,
                    "titulo_ats": a.titulo,
                    "local_h": h.local_texto,
                    "local_ats": a.local_texto,
                    "nota_titulo": round(nota, 4),
                    "modo_titulo": modo,
                    "paises_h": ",".join(sorted(ph)),
                    "pais_ats": pa,
                    "pais": compatibilidade_pais(ph, pa),
                    "nota_descricao": None if (j := jaccard(h.descricao, a.descricao)) is None else round(j, 4),
                }

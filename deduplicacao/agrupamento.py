"""Agrupa anúncios em vagas.

Vaga = anúncios da mesma empresa com o mesmo título, o mesmo país e o mesmo
texto. Exemplo (tsmg, 16/12/2026): "AI/ML Data Contributor" aparece 78 vezes
no Lever, uma por cidade dos EUA, com a mesma descrição; o Himalayas mostra
uma por país.

1. Grupos do ATS: dois anúncios do mesmo board vão para o mesmo grupo quando
   título normalizado igual, país ISO igual (conhecido) e descrição >= LIMIAR_DESC.
2. Cada anúncio do Himalayas procura grupos do ATS com algum anúncio de mesmo
   título (pares.MODOS_MESMO_TITULO, nessa ordem de prioridade), país compatível
   e sobreposição de descrição >= LIMIAR_DESC (pares.sobreposicao).
   Um grupo só: entra nele. Mais de um: 'ambiguo', fica sozinho e não junta
   grupos. Nenhum: 'sem_par'.
Sem descrição de um dos lados não há prova de texto: não junta.
"""
from collections import defaultdict

from .pares import (
    MODOS_MESMO_TITULO,
    Anuncio,
    compatibilidade_pais,
    jaccard,
    normalizar_titulo,
    pais_ats,
    paises_himalayas,
    semelhanca_titulo,
    sobreposicao,
)

LIMIAR_DESC = 0.9
ORDEM_MODOS = ("igual", "prefixo", "contido")


class _UniaoBusca:
    def __init__(self):
        self.pai = {}

    def achar(self, x):
        self.pai.setdefault(x, x)
        while self.pai[x] != x:
            self.pai[x] = self.pai[self.pai[x]]
            x = self.pai[x]
        return x

    def unir(self, a, b):
        ra, rb = self.achar(a), self.achar(b)
        if ra != rb:
            self.pai[max(ra, rb)] = min(ra, rb)


def grupos_ats(anuncios_ats: list[Anuncio]) -> dict[str, str]:
    """chave_vaga -> chave do grupo (a menor chave_vaga do grupo)."""
    uf = _UniaoBusca()
    blocos = defaultdict(list)
    for a in anuncios_ats:
        uf.achar(a.chave_vaga)
        pais = pais_ats(a.pais_texto)
        if pais and a.descricao:
            blocos[(a.fonte, a.empresa_slug, normalizar_titulo(a.titulo), pais)].append(a)
    for membros in blocos.values():
        for i, a in enumerate(membros):
            for b in membros[i + 1 :]:
                if uf.achar(a.chave_vaga) == uf.achar(b.chave_vaga):
                    continue
                j = jaccard(a.descricao, b.descricao)
                if j is not None and j >= LIMIAR_DESC:
                    uf.unir(a.chave_vaga, b.chave_vaga)
    return {a.chave_vaga: uf.achar(a.chave_vaga) for a in anuncios_ats}


def ligar_himalayas(anuncios_h: list[Anuncio], anuncios_ats: list[Anuncio], grupo_de: dict[str, str]):
    """Uma decisão por anúncio do Himalayas, com a evidência."""
    ats_por_empresa = defaultdict(list)
    for a in anuncios_ats:
        ats_por_empresa[a.empresa_slug].append(a)

    for h in anuncios_h:
        ph = paises_himalayas(h.local_texto)
        por_modo = defaultdict(lambda: defaultdict(list))  # modo -> grupo -> anúncios que casaram
        for a in ats_por_empresa.get(h.empresa_slug, []):
            nota, modo = semelhanca_titulo(h.titulo, a.titulo)
            if modo not in MODOS_MESMO_TITULO:
                continue
            if compatibilidade_pais(ph, pais_ats(a.pais_texto)) != "compativel":
                continue
            s = sobreposicao(h.descricao, a.descricao)
            if s is None or s < LIMIAR_DESC:
                continue
            por_modo[modo][grupo_de[a.chave_vaga]].append((a.chave_vaga, round(nota, 4), modo, round(s, 4)))

        # título igual tem prioridade sobre prefixo, e prefixo sobre contido:
        # "with Russian language" casa igual com um grupo e contido com
        # "with Russian (UA) language"; vale só o igual.
        evidencias = next((por_modo[m] for m in ORDEM_MODOS if por_modo.get(m)), {})
        if len(evidencias) == 1:
            (grupo, ev), = evidencias.items()
            decisao = "mesma_vaga"
        elif len(evidencias) > 1:
            grupo, ev, decisao = None, [x for v in evidencias.values() for x in v], "ambiguo"
        else:
            grupo, ev, decisao = None, [], "sem_par"
        yield {
            "chave_h": h.chave_vaga,
            "empresa_slug": h.empresa_slug,
            "decisao": decisao,
            "grupo_ats": grupo,
            "qtd_grupos_candidatos": len(evidencias),
            "melhor_nota_titulo": max((x[1] for x in ev), default=None),
            "melhor_nota_descricao": max((x[3] for x in ev), default=None),
        }


def agrupar(anuncios: list[Anuncio]):
    """Devolve (mapa chave_vaga -> chave_grupo, decisões do Himalayas)."""
    ats = [a for a in anuncios if a.fonte != "himalayas"]
    him = [a for a in anuncios if a.fonte == "himalayas"]
    grupo_de = grupos_ats(ats)
    decisoes = list(ligar_himalayas(him, ats, grupo_de))
    mapa = dict(grupo_de)
    for d in decisoes:
        mapa[d["chave_h"]] = d["grupo_ats"] if d["decisao"] == "mesma_vaga" else d["chave_h"]
    return mapa, decisoes


def estabilizar(mapa_novo: dict[str, str], mapa_antigo: dict[str, str]) -> dict[str, str]:
    """Troca as chaves dos grupos novos pelas da execução anterior, quando dá.

    Sem isso a chave de uma vaga (a menor chave_vaga do grupo) muda quando
    entra um anúncio de chave menor, e a extração da vaga é refeita e paga
    de novo. Regra: cada grupo novo herda a chave antiga que a maioria dos
    seus anúncios tinha; grupos maiores escolhem primeiro; chave antiga já
    usada por outro grupo (grupo que se dividiu) não é repetida, e o grupo
    fica com a menor chave_vaga dele ou, se essa também já estiver em uso,
    com uma derivada dela.
    """
    import hashlib
    from collections import Counter, defaultdict

    membros: dict[str, list[str]] = defaultdict(list)
    for anuncio, grupo in mapa_novo.items():
        membros[grupo].append(anuncio)

    usadas: set[str] = set()
    troca: dict[str, str] = {}
    for grupo, anuncios in sorted(membros.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        votos = Counter(mapa_antigo[a] for a in anuncios if a in mapa_antigo)
        escolhida = next((k for k, _ in sorted(votos.items(), key=lambda kv: (-kv[1], kv[0])) if k not in usadas), None)
        if escolhida is None:
            escolhida = min(anuncios)
            if escolhida in usadas:
                escolhida = hashlib.md5(f"grupo|{escolhida}".encode()).hexdigest()
        usadas.add(escolhida)
        troca[grupo] = escolhida
    return {a: troca[g] for a, g in mapa_novo.items()}

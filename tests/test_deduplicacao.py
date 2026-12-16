"""Casos tirados dos dados de 16/12/2026 (ver deduplicacao/gabarito_dificil.csv)."""
from deduplicacao.agrupamento import agrupar
from deduplicacao.pares import (
    Anuncio,
    compatibilidade_pais,
    normalizar_titulo,
    paises_himalayas,
    semelhanca_titulo,
    shingles,
    sobreposicao,
)
from deduplicacao.paises import para_iso2


def test_enfeites_do_himalayas_saem_do_titulo():
    assert normalizar_titulo("HR Specialist - Fully Remote | Up to $65/hr") == "hr specialist"
    assert normalizar_titulo("Code Editor Specialist - Fully Remote | Upto $65/hr") == "code editor specialist"
    assert normalizar_titulo("KI-Tester (m/w/d) – Deutschsprachig") == "ki tester deutschsprachig"


def test_idioma_diferente_nao_e_mesmo_titulo():
    # fuzzy passa de 0,9, mas a palavra diferente é a que distingue a vaga
    _, modo = semelhanca_titulo(
        "Data Verification Assistant with Chinese language", "Data Verification Assistant with Danish language"
    )
    assert modo == "aproximado"


def test_titulo_cortado_pelo_himalayas_e_prefixo():
    h = "Audio Transcription Specialist with finance background (Portuguese (BR regional "
    a = "Audio Transcription Specialist with finance background (Portuguese (BR regional variant) language)"
    assert semelhanca_titulo(h, a) == (1.0, "prefixo")


def test_prefixo_curto_nao_vale():
    assert semelhanca_titulo("Content Moderator", "Content Moderator with French language")[1] == "aproximado"


def test_contido_com_uma_palavra_a_mais():
    _, modo = semelhanca_titulo(
        "Staff Software Engineer, ML Performance Optimization",
        "Senior/Staff Software Engineer, ML Performance Optimization",
    )
    assert modo == "contido"


def test_paises():
    assert para_iso2("USA") == "US"
    assert para_iso2("United Kingdom") == "GB"
    assert para_iso2("Lao People's Democratic Republic") == "LA"
    assert para_iso2("DE") == "DE"
    for nao_pais in ("Europe", "Remote", "Any city", "European Union", "US | EU", "", None):
        assert para_iso2(nao_pais) is None
    assert paises_himalayas("Thailand; Vietnam") == {"TH", "VN"}
    assert compatibilidade_pais(frozenset({"TH"}), "VN") == "conflito"
    assert compatibilidade_pais(frozenset(), "VN") == "desconhecido"


def test_sobreposicao_texto_contido_e_texto_minusculo():
    longo = shingles(" ".join(f"palavra{i}" for i in range(40)))
    parte = shingles(" ".join(f"palavra{i}" for i in range(30)))
    assert sobreposicao(longo, parte) == 1.0
    minusculo = shingles("um dois tres quatro cinco seis sete")
    assert sobreposicao(minusculo, minusculo) is None  # menos de 10 trechos: sem prova


def _anuncio(chave, fonte, titulo, pais, texto, empresa="x"):
    local = pais if fonte == "himalayas" else None
    return Anuncio(chave, fonte, empresa, titulo, local, None if fonte == "himalayas" else pais, shingles(texto))


TEXTO = " ".join(f"termo{i}" for i in range(60))
OUTRO = " ".join(f"outro{i}" for i in range(60))


def test_mesmo_texto_em_paises_diferentes_nao_junta():
    an = [
        _anuncio("h1", "himalayas", "Affiliate Manager", "Serbia", TEXTO),
        _anuncio("a1", "ashby", "Affiliate Manager", "Serbia", TEXTO),
        _anuncio("a2", "ashby", "Affiliate Manager", "Romania", TEXTO),
    ]
    mapa, dec = agrupar(an)
    assert dec[0]["decisao"] == "mesma_vaga"
    assert mapa["h1"] == mapa["a1"] != mapa["a2"]


def test_regiao_com_varios_grupos_fica_ambiguo_e_nao_junta_grupos():
    an = [
        _anuncio("h1", "himalayas", "Team Lead EMEA", "Italy; Germany", TEXTO),
        _anuncio("a1", "lever", "Team Lead EMEA", "IT", TEXTO),
        _anuncio("a2", "lever", "Team Lead EMEA", "DE", TEXTO),
    ]
    mapa, dec = agrupar(an)
    assert dec[0]["decisao"] == "ambiguo"
    assert len({mapa["h1"], mapa["a1"], mapa["a2"]}) == 3


def test_sem_descricao_nao_junta():
    an = [
        _anuncio("h1", "himalayas", "Junior Recruiter with Italian", "Ukraine", TEXTO),
        _anuncio("a1", "lever", "Junior Recruiter with Italian", "UA", ""),
    ]
    _, dec = agrupar(an)
    assert dec[0]["decisao"] == "sem_par"


def test_mesmo_pais_texto_diferente_escolhe_o_texto():
    an = [
        _anuncio("h1", "himalayas", "Audio Transcription Specialist (Khmer language)", "Cambodia", TEXTO),
        _anuncio("a1", "lever", "Audio Transcription Specialist (Khmer language)", "KH", OUTRO),
        _anuncio("a2", "lever", "Audio Transcription Specialist (Khmer language)", "KH", TEXTO),
    ]
    mapa, dec = agrupar(an)
    assert dec[0]["decisao"] == "mesma_vaga"
    assert mapa["h1"] == mapa["a2"] != mapa["a1"]


def test_ats_mesmo_titulo_pais_e_texto_viram_um_grupo():
    an = [
        _anuncio("a1", "lever", "AI/ML Data Contributor", "US", TEXTO),
        _anuncio("a2", "lever", "AI/ML Data Contributor", "US", TEXTO),
        _anuncio("a3", "lever", "AI/ML Data Contributor", "CA", TEXTO),
    ]
    mapa, _ = agrupar(an)
    assert mapa["a1"] == mapa["a2"] != mapa["a3"]


def test_estabilizar_mantem_chave_quando_entra_anuncio_de_chave_menor():
    from deduplicacao.agrupamento import estabilizar
    antigo = {"b": "b", "c": "b", "x": "x"}
    novo = {"a": "a", "b": "a", "c": "a", "x": "x"}  # "a" entrou no grupo de b e c
    assert estabilizar(novo, antigo) == {"a": "b", "b": "b", "c": "b", "x": "x"}


def test_estabilizar_grupo_dividido_nao_repete_chave():
    from deduplicacao.agrupamento import estabilizar
    antigo = {"b": "b", "c": "b", "d": "b"}
    novo = {"b": "b", "c": "b", "d": "d"}  # d saiu do grupo
    r = estabilizar(novo, antigo)
    assert r["b"] == r["c"] == "b" and r["d"] != "b"


def test_estabilizar_sem_historico_usa_a_menor_chave():
    from deduplicacao.agrupamento import estabilizar
    assert estabilizar({"a": "a", "b": "a"}, {}) == {"a": "a", "b": "a"}


def test_estabilizar_idempotente():
    from deduplicacao.agrupamento import estabilizar
    novo = {"a": "a", "b": "a", "c": "c"}
    um = estabilizar(novo, {})
    assert estabilizar(novo, um) == um

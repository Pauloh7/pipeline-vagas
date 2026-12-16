"""Nome ou código de país -> ISO 3166-1 alpha-2. Sem correspondência exata, devolve None.

Sem busca aproximada: 'Europe', 'Remote' ou 'Any city' não são país e não
podem virar um por semelhança de texto.
"""
import unicodedata

import pycountry

# Grafias vistas nas fontes que o pycountry não reconhece por nome exato.
APELIDOS = {
    "usa": "US",
    "us": "US",
    "uk": "GB",
    "england": "GB",
    "south korea": "KR",
    "korea": "KR",
    "russia": "RU",
    "vietnam": "VN",
    "taiwan": "TW",
    "turkey": "TR",
    "czech republic": "CZ",
    "laos": "LA",
    "iran": "IR",
    "bolivia": "BO",
    "venezuela": "VE",
    "tanzania": "TZ",
    "moldova": "MD",
    "syria": "SY",
    "palestine": "PS",
    "kosovo": "XK",
    "cote d'ivoire": "CI",
    "ivory coast": "CI",
    "uae": "AE",
}


def _chave(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().replace("’", "'").split())


def para_iso2(texto: str | None) -> str | None:
    if not texto or not texto.strip():
        return None
    chave = _chave(texto)
    if chave in APELIDOS:
        return APELIDOS[chave]
    if len(chave) == 2:
        pais = pycountry.countries.get(alpha_2=chave.upper())
        return pais.alpha_2 if pais else None
    if len(chave) == 3:
        pais = pycountry.countries.get(alpha_3=chave.upper())
        if pais:
            return pais.alpha_2
    for pais in pycountry.countries:
        nomes = {pais.name, getattr(pais, "common_name", None), getattr(pais, "official_name", None)}
        if chave in {_chave(n) for n in nomes if n}:
            return pais.alpha_2
    return None

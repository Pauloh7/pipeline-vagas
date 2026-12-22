"""Country name or code -> ISO 3166-1 alpha-2. Without an exact match, returns None.

No fuzzy search: 'Europe', 'Remote' or 'Any city' are not countries and must
not turn into one by text similarity.
"""
import unicodedata

import pycountry

# Spellings seen in the sources that pycountry does not recognize by exact name.
ALIASES = {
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


def _key(text: str) -> str:
    no_accents = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(no_accents.lower().replace("’", "'").split())


def to_iso2(text: str | None) -> str | None:
    if not text or not text.strip():
        return None
    key = _key(text)
    if key in ALIASES:
        return ALIASES[key]
    if len(key) == 2:
        country = pycountry.countries.get(alpha_2=key.upper())
        return country.alpha_2 if country else None
    if len(key) == 3:
        country = pycountry.countries.get(alpha_3=key.upper())
        if country:
            return country.alpha_2
    for country in pycountry.countries:
        names = {country.name, getattr(country, "common_name", None), getattr(country, "official_name", None)}
        if key in {_key(n) for n in names if n}:
            return country.alpha_2
    return None

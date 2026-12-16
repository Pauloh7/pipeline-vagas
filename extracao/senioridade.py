"""Senioridade pelo título, só com palavra explícita. Sem palavra, 'not_stated'.

O llama3.1:8b acertou 5 de 10 no gabarito de ajuste (16/12/2026): marcava
'mid' em "Mid-Market Sales Executive" (mid-market é o segmento de clientes) e
'senior' em vaga que só dizia "experienced".
"""
import re
import unicodedata

# Cargos com "manager" no nome que não indicam nível de gestão.
_MANAGER_DE_CARGO = re.compile(
    r"\b(account|product|project|program|programme|community|customer success|success|social media|"
    r"content|marketing|partner|channel|store|retail|office|case|property|category)\s+manager\b"
)

_REGRAS = [  # ordem importa: a primeira que casar vale
    ("intern", r"\b(intern|internship|trainee|estagi\w*|werkstudent|praktikum)\b"),
    ("director", r"\b(director|diretor\w*|vp|vice president|head of)\b"),
    ("lead", r"\b(lead|principal|staff|tech lead|team lead)\b"),
    ("senior", r"\b(senior|sr|snr)\b"),
    ("mid", r"\b(mid|mid level|ssr|semi senior|semisenior|pleno|intermediate)\b"),
    ("junior", r"\b(junior|jr|entry level)\b"),
    ("manager", r"\bmanager\b"),
]


def senioridade_do_titulo(titulo: str | None) -> str:
    t = unicodedata.normalize("NFKD", titulo or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"mid[\s-]*market", " ", t)  # segmento de clientes, não nível
    t = re.sub(r"[^a-z0-9]+", " ", t)
    for nivel, padrao in _REGRAS:
        if re.search(padrao, t):
            if nivel == "manager" and _MANAGER_DE_CARGO.search(t):
                continue
            return nivel
    return "not_stated"

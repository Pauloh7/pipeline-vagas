"""Seniority from the title, only with an explicit word. Without one, 'not_stated'.

llama3.1:8b got 5 of 10 right on the tuning gold set (16/12/2026): it marked
'mid' on "Mid-Market Sales Executive" (mid-market is the customer segment) and
'senior' on a job that only said "experienced".
"""
import re
import unicodedata

# Job titles with "manager" in the name that do not mean a management level.
_MANAGER_AS_ROLE = re.compile(
    r"\b(account|product|project|program|programme|community|customer success|success|social media|"
    r"content|marketing|partner|channel|store|retail|office|case|property|category)\s+manager\b"
)

# Order matters: the first match wins. The patterns also cover Portuguese, Spanish and
# German titles (estagiário, diretor, pleno, Werkstudent).
_RULES = [
    ("intern", r"\b(intern|internship|trainee|estagi\w*|werkstudent|praktikum)\b"),
    ("director", r"\b(director|diretor\w*|vp|vice president|head of)\b"),
    ("lead", r"\b(lead|principal|staff|tech lead|team lead)\b"),
    ("senior", r"\b(senior|sr|snr)\b"),
    ("mid", r"\b(mid|mid level|ssr|semi senior|semisenior|pleno|intermediate)\b"),
    ("junior", r"\b(junior|jr|entry level)\b"),
    ("manager", r"\bmanager\b"),
]


def seniority_from_title(title: str | None) -> str:
    t = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"mid[\s-]*market", " ", t)  # customer segment, not a level
    t = re.sub(r"[^a-z0-9]+", " ", t)
    for level, pattern in _RULES:
        if re.search(pattern, t):
            if level == "manager" and _MANAGER_AS_ROLE.search(t):
                continue
            return level
    return "not_stated"

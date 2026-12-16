"""Formato da resposta do modelo e checagem de evidência.

Os campos do esquema ficam em inglês: com nomes em português o llama3.2
traduzia as habilidades ("linguagem inglesa", "escrever"), visto em
16/12/2026. O trecho vem antes do nome para o modelo copiar o texto primeiro.

Toda habilidade traz o trecho da descrição em que aparece. Trecho que não está
no texto da vaga é tratado como invenção e a habilidade não entra no resultado.
"""
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel, Field

MAX_HABILIDADES = 25

Categoria = Literal["programming_language", "framework", "tool", "platform", "database", "methodology", "spoken_language", "other"]
Senioridade = Literal["intern", "junior", "mid", "senior", "lead", "manager", "director", "not_stated"]
Formacao = Literal["not_required", "technical", "bachelor", "postgraduate", "not_stated"]


class Habilidade(BaseModel):
    evidence: str = Field(description="Exact words copied from the posting that mention the skill")
    skill: str = Field(description="The skill as written in the evidence, e.g. 'Python', 'SQL', 'Figma'")
    category: Categoria
    required: bool = Field(description="false only if the posting says preferred, nice to have, bonus or plus")


class Requisitos(BaseModel):
    # Sem limite rígido: o prompt pede no máximo MAX_HABILIDADES, mas a API não
    # impõe maxItems, e em 16/12/2026 332 vagas voltaram com mais de 25 itens;
    # rejeitar a vaga inteira por isso perdia tudo.
    skills: list[Habilidade]
    seniority: Senioridade
    years_evidence: str | None = Field(description="Exact words stating the years of experience, or null")
    min_years_experience: int | None = Field(description="Number of years from years_evidence, or null")
    education: Formacao


def _normalizar(texto: str) -> str:
    t = unicodedata.normalize("NFKC", texto or "").lower()
    t = t.replace("’", "'").replace("–", "-").replace("—", "-")
    return " ".join(re.findall(r"\w+|[^\w\s]", t))


def trecho_no_texto(trecho: str | None, texto: str) -> bool:
    if not trecho or len(trecho.strip()) < 2:
        return False
    return _normalizar(trecho) in _normalizar(texto)


# Sufixos que o modelo acrescenta e que não estão no texto ("Embedded Systems Experience").
_SUFIXOS = re.compile(r"\s+(experience|skills?|knowledge|proficiency|expertise|background|tools?)$", re.I)
# "&" só separa com espaço em volta: "GD&T" é um nome só.
_SEPARADORES = re.compile(r"\s*(?:,|;|/|\band\b|\bor\b)\s*|\s+&\s+", re.I)
# Não são habilidades: têm campo próprio ou são outro tipo de requisito.
# Carteira de motorista aparece em vários idiomas (permis B, permiso de conducir).
_NAO_HABILIDADE = re.compile(
    r"\b(degree|bachelor|master|mba|phd|diploma|ged|years?|licen[cs]e|licencia|background check|"
    r"driving record|attention to detail|problem[- ]solving|communication|teamwork|self[- ]?starter|"
    r"permis|permiso|f[uü]hrerschein|carteira de motorista|habilita[cç][aã]o)\b",
    re.I,
)


# Prefixos em que a barra não separa itens: "pre/post deployment" é um nome só.
_BARRA_DE_PREFIXO = re.compile(r"\b(pre|post|front|back|full|co|in|out|on|off|up|down|inbound|outbound)\s*/\s*(?=\w)", re.I)
_BARRA_PROTEGIDA = "∕"  # 'division slash', trocada de volta depois do split
# Siglas que são um nome só. Sem isso, em 16/12/2026 "A/B testing" virava "A"
# (40 empresas) e "CI/CD" virava "CI" e "CD" (142 e 115 empresas).
_SIGLA_COM_BARRA = re.compile(r"\b(CI/CD|CI/CT|A/B|UI/UX|UX/UI|TCP/IP|PL/SQL|I/O|AR/VR|VR/AR|B2B/B2C|FP&A)\b", re.I)


def partes_do_nome(nome: str) -> list[str]:
    """'Python, PyTorch and Hugging Face' -> ['Python', 'PyTorch', 'Hugging Face']."""
    n = nome.replace("_", " ")
    n = _BARRA_DE_PREFIXO.sub(lambda m: m.group(1) + _BARRA_PROTEGIDA, n)
    n = _SIGLA_COM_BARRA.sub(lambda m: m.group(0).replace("/", _BARRA_PROTEGIDA), n)
    n = re.sub(r"\s*\((language|spoken language|programming language|or similar|etc\.?)\)\s*", " ", n, flags=re.I)
    n = re.sub(r",?\s*etc\.?$", "", n.strip(), flags=re.I)
    partes = []
    for p in _SEPARADORES.split(n):
        p = _SUFIXOS.sub("", p.strip(" .:-")).replace(_BARRA_PROTEGIDA, "/")
        if p and len(p) <= 60:
            partes.append(p)
    return partes


def validar(req: Requisitos, texto: str) -> dict:
    """Separa o que tem evidência no texto do que não tem.

    Cada parte do nome é aceita só se aparece no trecho citado e o trecho está
    no texto da vaga (exceção: siglas de 1 ou 2 letras, como 'R', 'C', 'Go',
    precisam aparecer como palavra no trecho).
    """
    aceitas, rejeitadas, vistas = [], [], set()
    for h in req.skills:
        trecho_ok = trecho_no_texto(h.evidence, texto)
        for parte in partes_do_nome(h.skill):
            item = {"habilidade": parte, "categoria": h.category, "obrigatoria": h.required, "trecho": h.evidence}
            if _NAO_HABILIDADE.search(parte):
                rejeitadas.append({**item, "motivo": "nao_e_habilidade"})
                continue
            np_, nt = _normalizar(parte), _normalizar(h.evidence)
            na_evidencia = re.search(rf"(?<!\w){re.escape(np_)}(?!\w)", nt) is not None
            if not (trecho_ok and na_evidencia):
                rejeitadas.append({**item, "motivo": "sem_evidencia"})
            elif np_ not in vistas:
                vistas.add(np_)
                aceitas.append(item)

    anos = req.min_years_experience
    anos_ok = None
    if anos is not None:
        anos_ok = trecho_no_texto(req.years_evidence, texto) and bool(re.search(rf"\b{anos}\b", req.years_evidence or ""))
    return {
        "habilidades": aceitas,
        "habilidades_rejeitadas": rejeitadas,
        "senioridade_modelo": req.seniority,
        "anos_experiencia_min": anos if anos_ok else None,
        "anos_experiencia_rejeitado": anos if anos_ok is False else None,
        "formacao": req.education,
    }

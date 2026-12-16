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
    skills: list[Habilidade] = Field(max_length=MAX_HABILIDADES)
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


def validar(req: Requisitos, texto: str) -> dict:
    """Separa o que tem evidência no texto do que não tem."""
    aceitas, rejeitadas, vistas = [], [], set()
    for h in req.skills:
        ok = trecho_no_texto(h.evidence, texto) and _normalizar(h.skill) in _normalizar(h.evidence)
        item = {"habilidade": h.skill.strip(), "categoria": h.category, "obrigatoria": h.required, "trecho": h.evidence}
        if not ok:
            rejeitadas.append(item)
        elif _normalizar(h.skill) not in vistas:
            vistas.add(_normalizar(h.skill))
            aceitas.append(item)

    anos = req.min_years_experience
    anos_ok = None
    if anos is not None:
        anos_ok = trecho_no_texto(req.years_evidence, texto) and bool(re.search(rf"\b{anos}\b", req.years_evidence or ""))
    return {
        "habilidades": aceitas,
        "habilidades_rejeitadas": rejeitadas,
        "senioridade": req.seniority,
        "anos_experiencia_min": anos if anos_ok else None,
        "anos_experiencia_rejeitado": anos if anos_ok is False else None,
        "formacao": req.education,
    }

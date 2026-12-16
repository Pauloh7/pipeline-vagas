"""Chamada ao Llama local pelo Ollama, com saída restrita ao esquema Requisitos.

Checagens que transformam a resposta em erro (nunca em "sem requisitos"):
- prompt perto do num_ctx: o Ollama corta o começo do prompt sem avisar;
- done_reason diferente de 'stop' (resposta cortada por num_predict);
- JSON que não valida no esquema.
"""
import time

import ollama
from pydantic import ValidationError

from .esquema import Requisitos

MODELO = "llama3.2:latest"
VERSAO_PROMPT = "v2"
NUM_CTX = 16384
MARGEM_CTX = 0.95

SISTEMA = """You extract job requirements from a job posting.
Rules:
- List only skills the posting asks the candidate to have (technical skills, tools, languages, methodologies, spoken languages).
- Do not list benefits, company products or things the company does.
- For every skill, first copy into "evidence" the exact words from the posting, then write the skill name exactly as it appears in the evidence. Do not translate. Do not paraphrase.
- If the posting does not mention a skill, do not list it. An empty list is fine.
- List each skill once. At most 25 skills.
- "required" is false only when the posting says preferred, nice to have, bonus or plus.
- "min_years_experience": the smallest number of years required, taken from "years_evidence"; both null if no number is stated.
- "seniority": from the title and text; "not_stated" if neither says it.
- "education": minimum education required; "not_stated" if not stated.
Answer only with JSON."""


class ErroExtracao(Exception):
    pass


def extrair(titulo: str, texto: str, cliente: ollama.Client | None = None) -> tuple[Requisitos, dict]:
    cliente = cliente or ollama.Client()
    inicio = time.monotonic()
    resp = cliente.chat(
        model=MODELO,
        messages=[
            {"role": "system", "content": SISTEMA},
            {"role": "user", "content": f"Job title: {titulo}\n\nJob posting:\n{texto}"},
        ],
        format=Requisitos.model_json_schema(),
        options={"num_ctx": NUM_CTX, "temperature": 0, "num_predict": 2048, "repeat_penalty": 1.1},
    )
    meta = {
        "modelo": MODELO,
        "versao_prompt": VERSAO_PROMPT,
        "tokens_entrada": resp.prompt_eval_count,
        "tokens_saida": resp.eval_count,
        "segundos": round(time.monotonic() - inicio, 2),
        "done_reason": resp.done_reason,
    }
    if resp.prompt_eval_count is None or resp.prompt_eval_count >= MARGEM_CTX * NUM_CTX:
        raise ErroExtracao(f"prompt pode ter sido cortado: {resp.prompt_eval_count} tokens de {NUM_CTX}")
    if resp.done_reason != "stop":
        raise ErroExtracao(f"resposta não terminou: done_reason={resp.done_reason}")
    try:
        return Requisitos.model_validate_json(resp.message.content), meta
    except ValidationError as e:
        raise ErroExtracao(f"JSON fora do esquema: {e.errors()[:3]}") from e

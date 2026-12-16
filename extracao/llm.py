"""Chamada ao Llama local pelo Ollama, com saída restrita ao esquema Requisitos.

Checagens que transformam a resposta em erro (nunca em "sem requisitos"):
- prompt maior que num_ctx - num_predict: o Ollama corta o começo do prompt sem avisar;
- done_reason diferente de 'stop' (resposta cortada por num_predict);
- JSON que não valida no esquema.
"""
import time

import ollama
from pydantic import ValidationError

from .esquema import Requisitos

MODELO = "llama3.1:8b"
VERSAO_PROMPT = "v3"
# 8192 cabe inteiro nos 8 GB da RTX 3070 com o llama3.1:8b; com 16384 ficavam 8% na CPU
# (ollama ps, 16/12/2026) e cada vaga levava ~15 s.
NUM_CTX = 8192
NUM_PREDICT = 2048

SISTEMA = """You extract the skills a job posting asks for.
What counts as a skill: programming languages, frameworks, tools, software, platforms, databases, technical methods (e.g. "load testing", "fine-tuning"), domain techniques (e.g. "cost estimating"), and spoken languages.
What does NOT count: personality traits and soft skills (communication, attention to detail, problem-solving, adaptability), degrees, years of experience, licenses, background checks, benefits, the company's own products.
Rules:
- One skill per item. If the posting lists several ("Python, PyTorch and Hugging Face"), make one item for each.
- "skill": the shortest name, 1 to 4 words, written exactly as in the posting. Do not add words like "experience", "skills" or "knowledge". Do not translate.
- "evidence": the exact words from the posting that mention the skill. Copy them, do not paraphrase.
- Include skills from responsibilities, requirements and nice-to-have sections. "required" is false only when the posting says preferred, nice to have, bonus or plus.
- List each skill once. At most 25 skills. If the posting asks for no skill, return an empty list.
- "min_years_experience": the smallest number of years the candidate must have ("5 to 7 years" means 5), taken from "years_evidence"; both null if no number is stated. Ignore years that describe the company or its founders.
- "seniority": "not_stated" unless the title says it.
- "education": minimum education required; "not_stated" if not stated.
Answer only with JSON."""


class ErroExtracao(Exception):
    pass


def extrair(
    titulo: str, texto: str, cliente: ollama.Client | None = None, modelo: str = MODELO
) -> tuple[Requisitos, dict]:
    cliente = cliente or ollama.Client()
    inicio = time.monotonic()
    resp = cliente.chat(
        model=modelo,
        messages=[
            {"role": "system", "content": SISTEMA},
            {"role": "user", "content": f"Job title: {titulo}\n\nJob posting:\n{texto}"},
        ],
        format=Requisitos.model_json_schema(),
        options={"num_ctx": NUM_CTX, "temperature": 0, "num_predict": NUM_PREDICT, "repeat_penalty": 1.1},
    )
    meta = {
        "modelo": modelo,
        "versao_prompt": VERSAO_PROMPT,
        "tokens_entrada": resp.prompt_eval_count,
        "tokens_saida": resp.eval_count,
        "segundos": round(time.monotonic() - inicio, 2),
        "done_reason": resp.done_reason,
    }
    # o prompt tem de deixar espaço para a resposta inteira; perto do limite o
    # Ollama corta o começo do prompt sem avisar
    if resp.prompt_eval_count is None or resp.prompt_eval_count > NUM_CTX - NUM_PREDICT:
        raise ErroExtracao(f"prompt pode ter sido cortado: {resp.prompt_eval_count} tokens, limite {NUM_CTX - NUM_PREDICT}")
    if resp.done_reason != "stop":
        raise ErroExtracao(f"resposta não terminou: done_reason={resp.done_reason}")
    try:
        return Requisitos.model_validate_json(resp.message.content), meta
    except ValidationError as e:
        raise ErroExtracao(f"JSON fora do esquema: {e.errors()[:3]}") from e

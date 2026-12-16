"""Mesma extração de extracao/llm.py, pela API do Claude (saída estruturada).

A chave vem de ANTHROPIC_API_KEY, carregada do .env da raiz do projeto.
Mesmo prompt (llm.SISTEMA), mesmo esquema e mesma checagem de evidência
(esquema.validar), para comparar com o Llama nos mesmos gabaritos.

Viram erro, nunca "sem requisitos": stop_reason diferente de end_turn
(max_tokens corta a resposta, refusal recusa) e saída que não valida no esquema.
"""
import time
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from .esquema import Requisitos
from .llm import SISTEMA, VERSAO_PROMPT, ErroExtracao

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

MODELO = "claude-haiku-5-5"
ESFORCO = "low"
MAX_TOKENS = 8000
# US$ por milhão de tokens, Haiku 5.5 até 100K de prompt (tabela do skill claude-api, cache de 2026-11-03)
PRECO = {"claude-haiku-5-5": (0.10, 0.50)}


def extrair(titulo: str, texto: str, cliente: anthropic.Anthropic | None = None,
            modelo: str = MODELO, esforco: str = ESFORCO) -> tuple[Requisitos, dict]:
    cliente = cliente or anthropic.Anthropic()
    inicio = time.monotonic()
    resp = cliente.messages.parse(
        model=modelo,
        max_tokens=MAX_TOKENS,
        system=SISTEMA,
        output_config={"effort": esforco},
        messages=[{"role": "user", "content": f"Job title: {titulo}\n\nJob posting:\n{texto}"}],
        output_format=Requisitos,
    )
    u = resp.usage
    entrada, saida = PRECO.get(modelo, (None, None))
    meta = {
        "modelo": modelo,
        "versao_prompt": VERSAO_PROMPT,
        "esforco": esforco,
        "tokens_entrada": u.input_tokens,
        "tokens_saida": u.output_tokens,
        "custo_usd": None if entrada is None else round(u.input_tokens / 1e6 * entrada + u.output_tokens / 1e6 * saida, 6),
        "segundos": round(time.monotonic() - inicio, 2),
        "done_reason": resp.stop_reason,
        "request_id": resp._request_id,
    }
    if resp.stop_reason != "end_turn":
        detalhe = f" ({resp.stop_details.category})" if resp.stop_reason == "refusal" and resp.stop_details else ""
        raise ErroExtracao(f"resposta não terminou: stop_reason={resp.stop_reason}{detalhe}")
    if resp.parsed_output is None:
        raise ErroExtracao("saída não validou no esquema")
    return resp.parsed_output, meta

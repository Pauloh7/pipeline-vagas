"""The same extraction as extraction/llm.py, through the Claude API (structured output).

The key comes from ANTHROPIC_API_KEY, loaded from the .env at the project root.
Same prompt (llm.SYSTEM), same schema and same evidence check
(schema.validate), to compare with Llama on the same gold sets.

These become errors, never "no requirements": a stop_reason other than end_turn
(max_tokens cuts the answer, refusal declines) and output that does not validate
against the schema.
"""
import time
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from .llm import PROMPT_VERSION, SYSTEM, ExtractionError
from .schema import Requirements

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

MODEL = "claude-haiku-5-5"
EFFORT = "low"
MAX_TOKENS = 8000
# US$ per million tokens, Haiku 5.5 up to 100K of prompt (claude-api skill table, cache of 2026-11-03)
PRICE = {"claude-haiku-5-5": (0.10, 0.50)}


def extract(title: str, text: str, client: anthropic.Anthropic | None = None,
            model: str = MODEL, effort: str = EFFORT) -> tuple[Requirements, dict]:
    client = client or anthropic.Anthropic()
    start = time.monotonic()
    resp = client.messages.parse(
        model=model,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        output_config={"effort": effort},
        messages=[{"role": "user", "content": f"Job title: {title}\n\nJob posting:\n{text}"}],
        output_format=Requirements,
    )
    u = resp.usage
    input_price, output_price = PRICE.get(model, (None, None))
    meta = {
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "effort": effort,
        "input_tokens": u.input_tokens,
        "output_tokens": u.output_tokens,
        "cost_usd": None if input_price is None else round(u.input_tokens / 1e6 * input_price + u.output_tokens / 1e6 * output_price, 6),
        "seconds": round(time.monotonic() - start, 2),
        "done_reason": resp.stop_reason,
        "request_id": resp._request_id,
    }
    if resp.stop_reason != "end_turn":
        detail = f" ({resp.stop_details.category})" if resp.stop_reason == "refusal" and resp.stop_details else ""
        raise ExtractionError(f"answer did not finish: stop_reason={resp.stop_reason}{detail}")
    if resp.parsed_output is None:
        raise ExtractionError("output did not validate against the schema")
    return resp.parsed_output, meta

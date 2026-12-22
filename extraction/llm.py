"""Call to the local Llama through Ollama, with the output restricted to the Requirements schema.

Checks that turn the answer into an error (never into "no requirements"):
- prompt longer than num_ctx - num_predict: Ollama silently cuts the start of the prompt;
- done_reason other than 'stop' (answer cut by num_predict);
- JSON that does not validate against the schema.
"""
import time

import ollama
from pydantic import ValidationError

from .schema import Requirements

MODEL = "llama3.1:8b"
PROMPT_VERSION = "v3"
# 8192 fits entirely in the 8 GB of the RTX 3070 with llama3.1:8b; with 16384, 8% ran on the CPU
# (ollama ps, 16/12/2026) and each job took ~15 s.
NUM_CTX = 8192
NUM_PREDICT = 2048

SYSTEM = """You extract the skills a job posting asks for.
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


class ExtractionError(Exception):
    pass


def extract(
    title: str, text: str, client: ollama.Client | None = None, model: str = MODEL
) -> tuple[Requirements, dict]:
    client = client or ollama.Client()
    start = time.monotonic()
    resp = client.chat(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"Job title: {title}\n\nJob posting:\n{text}"},
        ],
        format=Requirements.model_json_schema(),
        options={"num_ctx": NUM_CTX, "temperature": 0, "num_predict": NUM_PREDICT, "repeat_penalty": 1.1},
    )
    meta = {
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "input_tokens": resp.prompt_eval_count,
        "output_tokens": resp.eval_count,
        "seconds": round(time.monotonic() - start, 2),
        "done_reason": resp.done_reason,
    }
    # the prompt must leave room for the whole answer; near the limit
    # Ollama silently cuts the start of the prompt
    if resp.prompt_eval_count is None or resp.prompt_eval_count > NUM_CTX - NUM_PREDICT:
        raise ExtractionError(f"prompt may have been cut: {resp.prompt_eval_count} tokens, limit {NUM_CTX - NUM_PREDICT}")
    if resp.done_reason != "stop":
        raise ExtractionError(f"answer did not finish: done_reason={resp.done_reason}")
    try:
        return Requirements.model_validate_json(resp.message.content), meta
    except ValidationError as e:
        raise ExtractionError(f"JSON outside the schema: {e.errors()[:3]}") from e

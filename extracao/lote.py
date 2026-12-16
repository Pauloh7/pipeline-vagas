"""Extração pela Message Batches API do Claude (50% do preço, resultado em horas).

Uso:
  python -m extracao.lote enviar data/vagas.duckdb [--limite N]
  python -m extracao.lote coletar data/vagas.duckdb <batch_id>
  python -m extracao.lote esperar data/vagas.duckdb <batch_id>   # consulta a cada 5 min e coleta no fim
  python -m extracao.lote executar data/vagas.duckdb              # enviar + esperar (usado pelo Dagster)

'enviar' manda as vagas ainda sem extração válida no arquivo deste modelo e
versão de prompt, e guarda em data/extracao/lotes/<batch_id>.json o hash do
texto de cada vaga. 'coletar' grava no mesmo JSONL que extracao.executar usa
(o dbt lê todos), aplicando a mesma checagem de evidência. Vaga cujo texto
mudou desde o envio, ou cujo resultado não foi sucesso, vira 'erro' e é
reenviada no próximo 'enviar'.
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import anthropic
import duckdb
from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
from anthropic.types.messages.batch_create_params import Request
from pydantic import ValidationError

from . import claude
from .esquema import Requisitos, validar
from .executar import caminho_saida, hash_texto, ja_feitas
from .llm import SISTEMA, VERSAO_PROMPT
from .senioridade import senioridade_do_titulo

SAIDA = Path("data/extracao")
DESCONTO_LOTE = 0.5


def _vagas(db: str) -> dict[str, tuple[str, str]]:
    con = duckdb.connect(db, read_only=True)
    try:
        linhas = con.sql(
            """
            select v.chave_grupo, a.titulo, coalesce(a.descricao_texto, '')
            from main.fct_vaga v join main.int_vaga_unificada a on a.chave_vaga = v.chave_representante
            order by v.chave_grupo
            """
        ).fetchall()
    finally:
        con.close()
    return {k: (t, x) for k, t, x in linhas}


def _base(chave: str, titulo: str, texto: str) -> dict:
    return {
        "chave_grupo": chave,
        "hash_texto": hash_texto(titulo, texto),
        "modelo": claude.MODELO,
        "versao_prompt": VERSAO_PROMPT,
        "senioridade": senioridade_do_titulo(titulo),
        "extraido_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def enviar(db: str, limite: int | None = None) -> str | None:
    arquivo = caminho_saida(SAIDA, claude.MODELO, VERSAO_PROMPT)
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    feitas = ja_feitas(arquivo)
    vagas = _vagas(db)
    pendentes = [(k, t, x) for k, (t, x) in vagas.items() if (k, hash_texto(t, x)) not in feitas]

    sem_texto = [(k, t, x) for k, t, x in pendentes if len(x.strip()) < 50]
    if sem_texto:
        with arquivo.open("a", encoding="utf-8") as f:
            for k, t, x in sem_texto:
                f.write(json.dumps({**_base(k, t, x), "situacao": "sem_texto",
                                    "detalhe": f"descrição com {len(x.strip())} caracteres"}, ensure_ascii=False) + "\n")
    pendentes = [p for p in pendentes if len(p[2].strip()) >= 50]
    if limite:
        pendentes = pendentes[:limite]
    print(f"{len(vagas)} vagas; {len(sem_texto)} sem texto gravadas; {len(pendentes)} para enviar", flush=True)
    if not pendentes:
        return None

    formato = {"type": "json_schema", "schema": anthropic.transform_schema(Requisitos)}
    requests = [
        Request(
            custom_id=k,
            params=MessageCreateParamsNonStreaming(
                model=claude.MODELO,
                max_tokens=claude.MAX_TOKENS,
                system=SISTEMA,
                output_config={"effort": claude.ESFORCO, "format": formato},
                messages=[{"role": "user", "content": f"Job title: {t}\n\nJob posting:\n{x}"}],
            ),
        )
        for k, t, x in pendentes
    ]
    lote = anthropic.Anthropic().messages.batches.create(requests=requests)
    registro = SAIDA / "lotes" / f"{lote.id}.json"
    registro.parent.mkdir(parents=True, exist_ok=True)
    registro.write_text(json.dumps({
        "batch_id": lote.id, "criado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "modelo": claude.MODELO, "versao_prompt": VERSAO_PROMPT, "esforco": claude.ESFORCO,
        "hash_por_chave": {k: hash_texto(t, x) for k, t, x in pendentes},
    }, ensure_ascii=False), encoding="utf-8")
    print(f"lote {lote.id} enviado com {len(requests)} vagas; situação {lote.processing_status}", flush=True)
    return lote.id


def _chaves_com_erro(arquivo: Path) -> set[str]:
    """Chaves cuja linha mais recente no arquivo é erro."""
    ultima: dict[str, dict] = {}
    for l in arquivo.read_text(encoding="utf-8").split(chr(10)):
        if l.strip():
            r = json.loads(l)
            ultima[r["chave_grupo"]] = r
    return {k for k, r in ultima.items() if r["situacao"] == "erro"}


def coletar(db: str, batch_id: str, so_erros: bool = False) -> dict:
    cliente = anthropic.Anthropic()
    lote = cliente.messages.batches.retrieve(batch_id)
    if lote.processing_status != "ended":
        return {"situacao_lote": lote.processing_status, "contagem": lote.request_counts.to_dict()}

    enviado = json.loads((SAIDA / "lotes" / f"{batch_id}.json").read_text(encoding="utf-8"))
    vagas = _vagas(db)
    arquivo = caminho_saida(SAIDA, enviado["modelo"], enviado["versao_prompt"])
    entrada_usd, saida_usd = claude.PRECO[enviado["modelo"]]
    contagem: dict[str, int] = {}
    custo = 0.0
    vistos = set()
    # --so-erros: recoleta (sem custo) só as vagas cuja última linha é erro
    alvo = _chaves_com_erro(arquivo) if so_erros else None
    with arquivo.open("a", encoding="utf-8") as f:
        for res in cliente.messages.batches.results(batch_id):
            chave = res.custom_id
            if alvo is not None and chave not in alvo:
                continue
            vistos.add(chave)
            titulo, texto = vagas.get(chave, ("", ""))
            base = _base(chave, titulo, texto)
            if chave not in vagas or base["hash_texto"] != enviado["hash_por_chave"].get(chave):
                reg = {**base, "situacao": "erro", "detalhe": "vaga sumiu ou texto mudou desde o envio do lote"}
            elif res.result.type != "succeeded":
                erro = getattr(res.result, "error", None)
                reg = {**base, "situacao": "erro", "detalhe": f"lote: {res.result.type} {getattr(erro, 'type', '') if erro else ''}".strip()}
            else:
                msg = res.result.message
                u = msg.usage
                c = (u.input_tokens / 1e6 * entrada_usd + u.output_tokens / 1e6 * saida_usd) * DESCONTO_LOTE
                custo += c
                meta = {"modelo": msg.model, "versao_prompt": enviado["versao_prompt"], "esforco": enviado["esforco"],
                        "tokens_entrada": u.input_tokens, "tokens_saida": u.output_tokens, "custo_usd": round(c, 6),
                        "segundos": None, "done_reason": msg.stop_reason, "batch_id": batch_id}
                texto_resp = next((b.text for b in msg.content if b.type == "text"), None)
                if msg.stop_reason != "end_turn" or texto_resp is None:
                    reg = {**base, "situacao": "erro", "detalhe": f"resposta não terminou: stop_reason={msg.stop_reason}", "meta": meta}
                else:
                    try:
                        req = Requisitos.model_validate_json(texto_resp)
                        # resposta crua guardada para revalidar depois sem pagar de novo
                        reg = {**base, "situacao": "ok", **validar(req, texto), "meta": meta,
                               "resposta_modelo": req.model_dump()}
                    except ValidationError as e:
                        reg = {**base, "situacao": "erro", "detalhe": f"JSON fora do esquema: {e.errors()[:2]}", "meta": meta}
            contagem[reg["situacao"]] = contagem.get(reg["situacao"], 0) + 1
            f.write(json.dumps(reg, ensure_ascii=False) + "\n")
    faltando = (alvo if alvo is not None else set(enviado["hash_por_chave"])) - vistos
    return {"situacao_lote": "ended", "gravado": contagem, "sem_resultado": len(faltando),
            "custo_usd_estimado": round(custo, 4), "arquivo": str(arquivo)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("acao", choices=["enviar", "coletar", "esperar", "executar"])
    ap.add_argument("db")
    ap.add_argument("batch_id", nargs="?")
    ap.add_argument("--limite", type=int)
    ap.add_argument("--so-erros", action="store_true", help="coletar: só vagas cuja última linha é erro")
    a = ap.parse_args(argv)
    if a.acao == "enviar":
        enviar(a.db, a.limite)
        return 0
    if a.acao == "executar":
        a.batch_id = enviar(a.db, a.limite)
        if a.batch_id is None:
            return 0
    if a.acao == "coletar":
        print(json.dumps(coletar(a.db, a.batch_id, a.so_erros), ensure_ascii=False))
    else:
        while True:
            r = coletar(a.db, a.batch_id)
            print(datetime.now().strftime("%H:%M"), json.dumps(r, ensure_ascii=False), flush=True)
            if r["situacao_lote"] == "ended":
                break
            time.sleep(300)
    return 0


if __name__ == "__main__":
    sys.exit(main())

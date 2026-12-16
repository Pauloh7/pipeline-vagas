# pipeline-vagas

Coleta vagas de várias fontes, junta a mesma vaga vinda de fontes diferentes, extrai os requisitos com LLM e carrega tudo num warehouse com modelagem dimensional.

## Etapas

| # | Etapa | Ferramenta | Estado |
|---|-------|------------|--------|
| 1 | Coleta bruta (Ashby, Lever, Himalayas) | Scrapy → JSONL em `data/raw` | feita |
| 2 | Staging e modelagem (stg → int → marts: `fct_vaga`, `dim_empresa`, `dim_local`, `dim_skill`) | DuckDB + dbt | a fazer |
| 3 | Deduplicação entre fontes (empresa + título + local normalizados, blocking + similaridade, avaliação com pares rotulados à mão) | Python/dbt | a fazer |
| 4 | Extração de requisitos (skills, senioridade, salário, remoto) em JSON validado | API do Claude | a fazer |
| 5 | Orquestração (assets, agenda diária, checagens) | Dagster | a fazer |

## Coleta

```
python -m venv .venv && .venv/Scripts/pip install scrapy pyyaml
.venv/Scripts/scrapy crawl ashby
.venv/Scripts/scrapy crawl lever
.venv/Scripts/scrapy crawl himalayas    # HIMALAYAS_MAX_PAGINAS (padrão 5 = 100 vagas)
```

Boards em `empresas.yaml`. Cada execução grava dois arquivos por fonte:

- `<execucao>_vagas.jsonl`: payload bruto de cada vaga, mais `fonte`, `board`, `id_fonte` e `coletado_em`
- `<execucao>_status.jsonl`: um registro por board (ou página do Himalayas) com `situacao` = `ok` | `vazio` | `erro`

Board que falhou não vira "0 vagas": fica registrado como `erro`, com o motivo.

### Comportamento das APIs (conferido em 16/12/2026)

- **Ashby** `api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true`: devolve `{"jobs": [...]}`. Board inexistente dá HTTP 404 com corpo `Not Found`.
- **Lever** `api.lever.co/v0/postings/{board}?mode=json`: devolve uma lista, que pode vir vazia. Board inexistente dá 404 com `{"ok": false, "error": "Document not found"}`.
- **Himalayas** `himalayas.app/jobs/api?limit=20&cursor=...`: feed geral com `totalCount` acima de 124 mil. O offset está depreciado e o cursor é o caminho indicado (campo `comments` da resposta). O `applicationLink` aponta para o próprio Himalayas, então a deduplicação com Ashby/Lever não pode usar a URL.

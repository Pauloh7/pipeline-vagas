# pipeline-vagas

Coleta vagas de várias fontes, junta a mesma vaga vinda de fontes diferentes, extrai os requisitos com LLM e carrega tudo num warehouse com modelagem dimensional.

## Etapas

| # | Etapa | Ferramenta | Estado |
|---|-------|------------|--------|
| 1 | Coleta bruta (Ashby, Lever, Himalayas) | Scrapy → JSONL em `data/raw` | feita |
| 2 | Staging e modelagem (stg → int → marts) | DuckDB + dbt | feita (sem `dim_skill`, que depende da etapa 4) |
| 3 | Deduplicação entre fontes (empresa + título + local normalizados, blocking + similaridade, avaliação com pares rotulados à mão) | Python/dbt | a fazer |
| 4 | Extração de requisitos (skills, senioridade, salário, remoto) em JSON validado | API do Claude | a fazer |
| 5 | Orquestração (assets, agenda diária, checagens) | Dagster | a fazer |

## Coleta

```
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/scrapy crawl ashby
.venv/Scripts/scrapy crawl lever
.venv/Scripts/scrapy crawl himalayas    # HIMALAYAS_MAX_PAGINAS (padrão 5 = 100 vagas)
```

Boards em `empresas.yaml`. Cada execução grava dois arquivos por fonte:

- `<execucao>_vagas.jsonl`: payload bruto de cada vaga, mais `fonte`, `board`, `id_fonte` e `coletado_em`
- `<execucao>_status.jsonl`: um registro por board (ou página do Himalayas) com `situacao` = `ok` | `vazio` | `erro`

Board que falhou não vira "0 vagas": fica registrado como `erro`, com o motivo.

O JSONL é separado só por `\n`. Os textos das vagas trazem U+2028 dentro das strings, então o `str.splitlines()` do Python quebra a leitura: use `split("\n")` ou um leitor de JSONL.

## Warehouse (dbt + DuckDB)

```
cd armazem
PYTHONIOENCODING=utf-8 ../.venv/Scripts/dbt build --profiles-dir .
```

O banco fica em `data/vagas.duckdb`. Para apontar para outro lugar: `VAGAS_DUCKDB=<arquivo>` e `--vars "{raw_dir: '<pasta raw>'}"`.

Estou no dbt v1 (`dbt-core` + `dbt-duckdb`, Apache 2.0). A v2 também suporta DuckDB, mas o pacote `dbt` da v2 tem licença proprietária, e o suporte do `dagster-dbt` à v2 não estava confirmado na documentação em 16/12/2026.

| Modelo | Grão |
|---|---|
| `stg_ashby__vaga`, `stg_lever__vaga`, `stg_himalayas__vaga` | um anúncio, na coleta mais recente, com primeira e última vez em que foi visto |
| `stg_coleta__status` | um registro de status da coleta |
| `int_vaga_unificada` | um anúncio por fonte, com as colunas comuns às três |
| `fct_anuncio_vaga` | um anúncio de vaga numa fonte |
| `dim_empresa` | uma empresa (slug) |
| `fct_coleta_board` | uma execução da coleta × board |

Valores que o staging não conhece não são encaixados em nenhuma categoria: saem como `desconhecido:<valor>` e reprovam o `accepted_values`. Seed `empresa_board` liga board de ATS à empresa. Salário fica no período original (ano, mês, hora…), sem converter.

Testado com mutação em 16/12/2026: 13 alterações no bruto (modalidade, vínculo e período de salário desconhecidos, dois componentes de salário, mínimo maior que o máximo, título, data e empresa ausentes); cada uma reprovou ao menos um teste.

### Comportamento das APIs (conferido em 16/12/2026)

- **Ashby** `api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true`: devolve `{"jobs": [...]}`. Board inexistente dá HTTP 404 com corpo `Not Found`.
- **Lever** `api.lever.co/v0/postings/{board}?mode=json`: devolve uma lista, que pode vir vazia. Board inexistente dá 404 com `{"ok": false, "error": "Document not found"}`.
- **Himalayas** `himalayas.app/jobs/api?limit=20&cursor=...`: feed geral com `totalCount` acima de 124 mil. O offset está depreciado e o cursor é o caminho indicado (campo `comments` da resposta). O `applicationLink` aponta para o próprio Himalayas, então a deduplicação com Ashby/Lever não pode usar a URL.

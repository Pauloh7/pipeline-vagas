# pipeline-vagas

[![CI](https://github.com/Pauloh7/pipeline-vagas/actions/workflows/ci.yml/badge.svg)](https://github.com/Pauloh7/pipeline-vagas/actions/workflows/ci.yml)

*[Read in English](README.md)*

Um pipeline de dados que coleta anúncios de vagas de três fontes, junta os repetidos, lê os requisitos de cada vaga com
um LLM e carrega tudo em um warehouse no DuckDB. Ele responde a uma pergunta simples: **o que as empresas pedem?**

**[Veja os resultados](https://pauloh7.github.io/pipeline-vagas/pt.html)**

[<picture><source media="(prefers-color-scheme: dark)" srcset="docs/rank-dark.svg"><img src="docs/rank-light.svg" alt="As dez habilidades mais pedidas. Contando vagas, Gmail é a segunda. Contando empresas, não está entre as dez primeiras."></picture>](https://pauloh7.github.io/pipeline-vagas/pt.html)

*11.874 anúncios de 1.751 empresas, coletados em 16/12/2026. À esquerda, contando vagas; à direita, contando empresas.
Fonte: [`docs/results.json`](docs/results.json), gerado do warehouse por [`analysis/results.py`](analysis/results.py).*

## O que ele encontrou

Todas as contagens estão em [`docs/results.json`](docs/results.json) e são da coleta de 16/12/2026.

- **Contar vagas engana.** Gmail é a 2ª habilidade mais pedida em número de vagas e a 509ª em número de empresas: 1.440
  das suas 1.450 vagas são de uma única empresa (`example`). A demanda aqui é contada por empresa.
- **Python é a primeira linguagem de programação**, pedida por 241 empresas. JavaScript vem depois, com 116
  (`by_category`).
- **As vagas de engenharia de dados pedem primeiro Python e SQL**, os dois em 22 de 28 empresas (`data_engineer`). É uma
  amostra pequena: 38 vagas.

Isto não é o mercado de trabalho inteiro. São as páginas de vagas de 17 empresas e uma parte do feed da Himalayas, que lista
vagas remotas. A página só tem contagens, sem anúncios.

## Como funciona

```mermaid
flowchart TB
  A[Ashby, Lever, Himalayas] -->|Scrapy| B[JSONL bruto]
  B -->|dbt| C[Anúncios]
  C -->|Python| D[Vagas]
  D -->|Claude Haiku| E[Requisitos]
  E -->|dbt| F[Habilidades por vaga e empresa]
```

O Dagster roda as etapas em ordem, todo dia às 06:00 quando está ligado.

| Etapa | O que garante o resultado |
|---|---|
| Coleta | Uma página de vagas que falhou é registrada como erro, nunca como "0 vagas". |
| Warehouse | Um valor que os modelos não conhecem reprova em um teste do dbt. Ele não é forçado em uma categoria. |
| Junção dos repetidos | Título, país e texto precisam bater. Se mais de uma vaga serve, nada é juntado. |
| Requisitos | Uma habilidade só entra se o modelo citar o trecho, e se o trecho estiver no anúncio. |

Em 16/12/2026, a leitura de 9.713 vagas levou cerca de 10 minutos em um lote e custou US$ 3,07. Nas 10 vagas de
[`gold_test.json`](extraction/gold_test.json), rotuladas antes da execução, o modelo achou 83% das habilidades, e 82% do que
listou estava certo. Esses rótulos ainda não tiveram revisão humana. As tabelas completas estão em
[Como funciona](docs/how-it-works.pt-BR.md#extração-de-requisitos).

## Testes

[`tests/test_warehouse.py`](tests/test_warehouse.py) roda o caminho inteiro em uma amostra pequena de empresas inventadas:
arquivos brutos, dbt, junção, conferência dos trechos e página de resultados. Depois estraga um anúncio de nove formas, como
período de salário desconhecido, título ausente ou texto cortado, e cada uma precisa reprovar no teste do dbt escrito para
ela. O CI roda tudo a cada push.

## Como rodar

Python 3.12. Os testes não precisam de chave de API:

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # Linux e macOS: .venv/bin/pip
.venv/Scripts/python -m pytest
```

Para o pipeline real, coloque `ANTHROPIC_API_KEY` no `.env` (a extração é paga) ou use o Ollama, sem custo. Os comandos de
cada etapa estão em [Como funciona](docs/how-it-works.pt-BR.md). Para gerar a página pública a partir do warehouse:

```bash
.venv/Scripts/python -m analysis.results data/jobs.duckdb docs
```

## Mais

- [Como funciona](docs/how-it-works.pt-BR.md): cada etapa, as medições e os limites conhecidos
- [Radar de vagas](docs/job-radar.pt-BR.md): cruzamento das vagas com um currículo

## Licença

O código está sob a [licença MIT](LICENSE). Os títulos de vagas nos gabaritos (`dedup/`, `extraction/`) vêm dos anúncios públicos das empresas e não são cobertos pela licença MIT.

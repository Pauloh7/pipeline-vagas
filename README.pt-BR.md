# pipeline-vagas

[Read in English](README.md)

Coleta vagas de várias fontes, junta a mesma vaga vinda de fontes diferentes, extrai os requisitos com LLM e carrega tudo num warehouse com modelagem dimensional.

## Etapas

| # | Etapa | Ferramenta | Estado |
|---|-------|------------|--------|
| 1 | Coleta bruta (Ashby, Lever, Himalayas) | Scrapy → JSONL em `data/raw` | feita |
| 2 | Staging e modelagem (stg → int → marts) | DuckDB + dbt | feita (sem `dim_skill`, que depende da etapa 4) |
| 3 | Deduplicação: anúncios → vagas, dentro do ATS e entre ATS e Himalayas | Python + dbt | feita |
| 4 | Extração de requisitos (habilidades, anos de experiência, formação) | Claude Haiku 5.5 (Batch API); Llama 3.1 8B local como alternativa | feita |
| 5 | Orquestração (assets, agenda diária, checagens) | Dagster | feita |
| 6 | Cruzamento de um currículo com as vagas e página de resultado | DuckDB + HTML | feita |

## Coleta

```
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/scrapy crawl ashby
.venv/Scripts/scrapy crawl lever
.venv/Scripts/scrapy crawl himalayas    # HIMALAYAS_MAX_PAGES (padrão 5 = 100 vagas)
```

Boards em `companies.yaml`. Cada execução grava dois arquivos por fonte:

- `<run_id>_<spider>_jobs.jsonl`: payload bruto de cada vaga, mais `source`, `board`, `source_id` e `collected_at`
- `<run_id>_<spider>_status.jsonl`: um registro por board (ou página do Himalayas) com `status` = `ok` | `empty` | `error` | `company_not_found`

Board que falhou não vira "0 vagas": fica registrado como `error`, com o motivo.

O JSONL é separado só por `\n`. Os textos das vagas trazem U+2028 dentro das strings, então o `str.splitlines()` do Python quebra a leitura: use `split("\n")` ou um leitor de JSONL.

## Warehouse (dbt + DuckDB)

```
cd warehouse
PYTHONIOENCODING=utf-8 ../.venv/Scripts/dbt build --profiles-dir .
```

O banco fica em `data/jobs.duckdb`. Para apontar para outro lugar: `JOBS_DUCKDB=<arquivo>` e `--vars "{raw_dir: '<pasta raw>'}"`.

Estou no dbt v1 (`dbt-core` + `dbt-duckdb`, Apache 2.0). A v2 também suporta DuckDB, mas o pacote `dbt` da v2 tem licença proprietária, e o suporte do `dagster-dbt` à v2 não estava confirmado na documentação em 16/12/2026.

| Modelo | Grão |
|---|---|
| `stg_ashby__job`, `stg_lever__job`, `stg_himalayas__job` | um anúncio, na coleta mais recente, com primeira e última vez em que foi visto |
| `stg_collect__status` | um registro de status da coleta |
| `int_posting` | um anúncio por fonte, com as colunas comuns às três |
| `fct_job_posting` | um anúncio de vaga numa fonte |
| `dim_company` | uma empresa (slug) |
| `fct_collection_board` | uma execução da coleta × board |
| `fct_job`, `brg_posting_job` | uma vaga; ponte anúncio → vaga (deduplicação) |
| `fct_job_requirement`, `brg_job_skill`, `dim_skill` | requisitos por vaga; vaga × habilidade; uma habilidade normalizada (extração) |

Valores que o staging não conhece não são encaixados em nenhuma categoria: saem como `unknown:<valor>` e reprovam o `accepted_values`. Seed `company_board` liga board de ATS à empresa. Salário fica no período original (ano, mês, hora…), sem converter.

Testado com mutação em 16/12/2026: 13 alterações no bruto (modalidade, vínculo e período de salário desconhecidos, dois componentes de salário, mínimo maior que o máximo, título, data e empresa ausentes); cada uma reprovou ao menos um teste.

## Deduplicação

```
cd warehouse && ../.venv/Scripts/dbt build --profiles-dir . --exclude tag:dedup
cd .. && .venv/Scripts/python -m dedup.run data/jobs.duckdb
cd warehouse && ../.venv/Scripts/dbt build --profiles-dir . --select tag:dedup
.venv/Scripts/python -m dedup.evaluate data/jobs.duckdb   # compara com os gabaritos
.venv/Scripts/python -m pytest tests
```

**Vaga** = anúncios da mesma empresa com o mesmo título, o mesmo país e o mesmo texto. A tsmg, por exemplo, publica "AI/ML Data Contributor" 78 vezes no Lever, uma por cidade dos EUA, com a mesma descrição, e o Himalayas mostra uma por país. Escolher "o par" entre os 78 não faz sentido, por isso o resultado é um grupo, não um par.

1. **Grupos do ATS:** mesmo board, título normalizado igual, país ISO igual e Jaccard da descrição (trechos de 5 palavras) ≥ 0,9.
2. **Himalayas:** a vaga procura grupos do ATS da mesma empresa com título igual, título cortado (o Himalayas corta perto de 80 caracteres) ou contido com no máximo 1 palavra a mais, nessa ordem de prioridade. O país do ATS precisa estar na lista de países do Himalayas, e o texto menor precisa estar ≥ 90% contido no maior (mínimo de 10 trechos).
3. **Decisão:** um grupo compatível → `same_job`. Mais de um → `ambiguous`, sem juntar nada; é o caso de vagas regionais ("EMEA market") com anúncios em vários países. Nenhum → `no_match`. Sem descrição de um dos lados não há prova de texto, então não junta.

Por que a nota fuzzy de título não é usada: entre "Data Verification Assistant with Chinese language" e "... with Danish language" ela passa de 0,9, e a palavra diferente é justamente a que distingue as vagas.

Resultado em 16/12/2026: 11.873 anúncios → 9.721 vagas; 332 vagas reúnem Himalayas e ATS (everai 57, tsmg 274, gofluent 1).

**Avaliação** (`dedup/gold*.csv`, rotulados por mim lendo os anúncios; revisão humana pendente):

| Gabarito | Anúncios | Precisão | Revocação |
|---|---|---|---|
| Aleatório: amostra sorteada, sem os anúncios olhados ao ajustar as regras | 87 (50 pares, 37 sem par) | 1,0 | 1,0 |
| Difícil: os casos que motivaram as regras | 26 (19 pares, 3 ambíguos, 2 sem prova, 2 indeterminados) | 1,0 | 1,0 |

O gabarito aleatório só tem pares "fáceis": a amostra reflete a distribuição real, e quase todos os pares têm título, país e texto iguais. Por isso existe o difícil. Cada regra reprova pelo menos um caso dele quando é retirada:

| Versão | Aleatório | Difícil |
|---|---|---|
| Sem checagem de país | R 0,70 | R 0,79 |
| Título só por nota fuzzy ≥ 0,9 | R 0,92 | R 0,53 |
| Sem comparar descrição | — | P 0,90 |
| Jaccard no lugar da sobreposição | — | R 0,74 |

Limites conhecidos: só 7 empresas aparecem nas duas fontes; nenhum par Ashby × Lever; a mercor tem 790 vagas no Himalayas e nenhuma com par (os conjuntos não se cruzam). A zoox (título "Staff" × "Senior/Staff", texto reescrito) ficou `undetermined`.

## Extração de requisitos

Provedor padrão: **Claude Haiku 5.5 pela Message Batches API** (`extraction/batch.py`, chave `ANTHROPIC_API_KEY` no `.env`). Alternativa sem custo: **llama3.1:8b no Ollama** (`extraction/run.py`). Os dois usam o mesmo prompt, o mesmo esquema e a mesma checagem de evidência, e gravam no mesmo formato em `data/extraction/*.jsonl`. O dbt usa a extração mais recente de cada vaga.

```
.venv/Scripts/python -m extraction.batch run data/jobs.duckdb      # envia as pendentes e coleta no fim
.venv/Scripts/python -m extraction.batch collect data/jobs.duckdb <batch_id> --errors-only   # recoleta sem custo
.venv/Scripts/python -m extraction.revalidate data/jobs.duckdb     # reaplica a checagem às respostas guardadas, sem custo
```

**Nomes de habilidade:** na `dim_skill`, a chave é a grafia normalizada (minúsculas, sem acento e sem pontuação, com letras de qualquer alfabeto): "Node.js" = "nodejs", "inglés" = "inglês". Sinônimos vêm do seed `skill_alias`: 95 apelidos, todos conferidos nos dados, como "MS Excel" → Excel, "Deutsch" → German e "Google Cloud" → GCP. Siglas com barra (CI/CD, A/B, UI/UX, TCP/IP) não são separadas; antes "A/B testing" virava a habilidade "A", que aparecia em 40 empresas. Resultado em 16/12/2026: de 26.141 para 25.716 habilidades. Mais pedidas por número de empresas: English 398, Excel 287, Python 241, CRM 213, Microsoft Office 202, SQL 201, AI 193, AWS 192.

**Execução completa em 16/12/2026:** um lote de 9.713 vagas terminou em cerca de 10 minutos e custou US$ 3,07 (mais US$ 0,0009 do lote de teste). Resultado:
- 9.716 vagas `ok` e 6 `no_text`;
- 95.029 pares vaga × habilidade, 26.141 habilidades distintas;
- 332 vagas voltaram primeiro como erro: o modelo listou mais de 25 habilidades e o esquema local rejeitava a resposta inteira. Tirei o limite e recoletei sem custo.

| Gabarito de teste (10 vagas) | Cobertura | Precisão | Anos |
|---|---|---|---|
| llama3.1:8b | 0,60 | 0,57 | 9/10 |
| Haiku 5.5, piloto | 0,85 | 0,78 | 10/10 |
| Haiku 5.5, lote de produção | 0,83 | 0,82 | 10/10 |
| Haiku 5.5, só habilidades `recurring` | 0,62 | 0,86 | 10/10 |

### Llama local

```
ollama pull llama3.1:8b
.venv/Scripts/python -m extraction.run data/jobs.duckdb            # retoma de onde parou
.venv/Scripts/python -m extraction.evaluate data/jobs.duckdb extraction/gold_test.json [ollama|claude]
```

Cada vaga (o anúncio representante de `fct_job`) vai ao `llama3.1:8b` com saída restrita a um esquema JSON. O resultado é gravado em `data/extraction/llama3.1-8b_v3.jsonl`, só por acréscimo, para não travar o DuckDB durante horas.

**O que entra no resultado:**
- **Habilidade:** só com prova. O modelo cita o trecho; o trecho precisa estar no texto da vaga e o nome precisa estar no trecho. Listas ("Python, PyTorch and Hugging Face") são separadas, e cada item precisa da própria prova. Diploma, anos, carteira de motorista e traços de personalidade são descartados. O que foi rejeitado fica gravado com o motivo.
- **Anos de experiência:** o número precisa estar no trecho citado.
- **Senioridade:** vem do título, por regra, só quando há palavra explícita (Senior, SSr, Lead, Manager...). O modelo acertou 5 de 10; ele marcava `mid` em "Mid-Market".
- **Trava contra corte silencioso:** prompt maior que `num_ctx - num_predict` é erro, porque o Ollama corta o começo do prompt sem avisar. Resposta cortada e JSON fora do esquema também são erro, gravados com o motivo.

**Avaliação em 16/12/2026** (`extraction/gold_*.json`, rotulados por mim lendo as vagas; revisão humana pendente):

| Gabarito | Vagas | Cobertura | Precisão | Anos | Senioridade |
|---|---|---|---|---|---|
| Ajuste: usado para escrever o prompt e as regras | 10 | 0,60 | 0,75 | 10/10 | 10/10 |
| Teste: rotulado antes de rodar o modelo | 10 | 0,60 | 0,57 | 9/10 | 10/10 (todas `not_stated`) |

**Comparação de modelos nas mesmas 20 vagas do piloto (prompt v2):** `llama3.2` 3B aproveitou 23% das habilidades e capturou anos em 2 vagas; `llama3.1:8b` aproveitou 68% e capturou anos em 9. Com `num_ctx` 16384, o 8B ficava 8% na CPU e levava ~15 s por vaga; com 8192 roda 100% na GPU (RTX 3070, 8 GB) e leva ~7 s, o que dá cerca de 19 h para as 9.721 vagas.

**Limites do Llama:** precisão de 0,57 fora do conjunto de ajuste, com ruído de itens genéricos ("technical fluency", "Customer Service"). Na RTX 3070 a geração caiu de 48 para 20 tokens/s com outros programas usando a GPU, o que daria uns 2 dias para todas as vagas.

## Orquestração (Dagster)

```
set DAGSTER_HOME=%CD%\.dagster        (PowerShell: $env:DAGSTER_HOME="$PWD\.dagster")
.venv/Scripts/dagster dev -m orchestration.definitions      # interface em http://localhost:3000
```

São 23 assets (contados em 21/12/2026), com a ordem dada pelas dependências:

```
collect/{ashby,lever,himalayas,himalayas_company}  (Scrapy)
  -> dbt_base        (dbt build sem as tags dedup e extraction)
  -> dedup/*         (dedup.run)
  -> dbt_dedup       (fct_job, brg_posting_job)
  -> extraction/requirements_jsonl  (Batch API do Claude por padrão; EXTRACTION_PROVIDER=ollama para o llama3.1:8b)
  -> dbt_extraction  (fct_job_requirement, brg_job_skill, dim_skill)
```

- O job `daily_pipeline` roda todos os assets às 06:00 (America/Sao_Paulo).
- Cada coleta tem o check `no_board_with_error`, de severidade aviso. O asset falha se a coleta não trouxer nenhuma vaga.
- Os testes do dbt aparecem como asset checks.
- Os modelos de staging que leem arquivos (JSONL da coleta e da extração) estão ligados aos assets Python por `orchestration.definitions.Translator`.
- O protobuf está fixado abaixo da 7 e o `grpcio-health-checking` na 1.80.1: o dbt-core 1.12 exige protobuf < 7, e o `grpcio-health-checking` 1.86 que o Dagster instala exige protobuf ≥ 7.35 (conferido em 16/12/2026).

**Chave da vaga estável:** a cada execução, o grupo herda a chave anterior que a maioria dos seus anúncios tinha (`dedup.grouping.stabilize`). Assim, um anúncio novo não muda a chave e não obriga a refazer a extração paga. O representante da vaga (`fct_job.representative_key`) é escolhido à parte: anúncio do ATS antes do Himalayas, depois a menor chave.

## Radar de vagas (cruzamento com um currículo)

```
# profile/profile.json (fora do git): habilidades, anos de experiência, senioridades aceitas, país
.venv/Scripts/python -m analysis.match data/jobs.duckdb profile/profile.json data/analysis/match.json
.venv/Scripts/python -m analysis.focused_search profile/profile.json data/analysis/focused_himalayas.json   # opcional
.venv/Scripts/python -m analysis.broad_search data/jobs.duckdb profile/profile.json data/analysis/broad_search.json   # opcional
.venv/Scripts/python -m analysis.render_page data/analysis/match.json data/analysis/job_radar.html
```

Nada aqui chama API paga.

- **Nota de cada vaga:** peso das habilidades da vaga que o perfil tem ÷ (peso de todas + suavização).
  - O peso é a raridade da habilidade entre as empresas, `log(E / empresas que pedem)`. Habilidade obrigatória pesa 1 e desejável pesa 0,5.
  - A suavização impede que uma vaga com 3 habilidades genéricas fique acima de vagas com 12 em comum.
  - Idiomas não contam a favor.
- **Filtros:** local (aceita o país do perfil ou é remota sem país), senioridade pelo título, anos mínimos e pelo menos 3 habilidades em comum.
- **Lacunas:** habilidades obrigatórias que faltam no perfil, contadas por empresa entre as 300 vagas de maior nota.
- **Busca direta (`focused_search`):** consulta a busca do Himalayas por termos de uma área (aqui, scraping e crawling) e conta as habilidades do perfil no texto da vaga, sem extração por modelo. Existe porque a amostra de boards pode não ter vagas da área: em 16/12/2026, nenhuma das 39 vagas que pediam scraping era de scraping. O título "reverse engineer" só entra quando o texto da vaga fala de scraping ou anti-bot; em 21/12/2026 isso trouxe duas vagas da Zyte, e "bot detection" no título trouxe uma da Bright Data.

- **Empresas brasileiras (`broad_search`):** coleta a API pública da Greenhouse de 14 empresas brasileiras (Arco, BTG Pactual, Stone, C6 Bank, XP, QuintoAndar, Inter, Wellhub, EBANX, VTEX, Jusbrasil, Wildlife, Blip, RD Station) e as issues dos últimos 120 dias de repositórios de vagas no GitHub (backend-br, soujava, frontendbr, CocoaHeadsBrasil, datascience-br). Também Nubank e Belvo (Ashby), Kavak (Lever), Serasa Experian (SmartRecruiters, só Brasil) e BigDataCorp (Workable), achadas pelos links das páginas de carreira. Em 16/12/2026 foram 1.768 vagas. Desde 21/12/2026, também empresas que vendem scraping: Zyte (Workable), Apify, Exa e Firecrawl (Ashby) e ZenRows (Greenhouse), com a plataforma conferida pela API de cada uma. Na busca desse dia elas tinham 121 vagas, nenhuma com Brasil ou América Latina no local; entram para avisar quando abrirem uma. Também duas empresas de anti-bot: Fingerprint (Greenhouse), cujas vagas dizem que contrata remoto "from almost any country", e HUMAN Security (Ashby). Na busca de 21/12/2026 elas tinham 11 e 9 vagas. Ordena pelo peso das habilidades do perfil que aparecem no texto, sem modelo.
- **Sites internacionais (`open_boards`, chamado pelo `broad_search`):** as 5 últimas threads mensais "Who is hiring?" do Hacker News, pela API pública da Algolia, e os feeds RSS do We Work Remotely, cujos termos não tinham cláusula contra leitura automática em 22/12/2026. Cada vaga recebe um alcance: Brasil ou América Latina, mundo todo, remota com o país a conferir, ou fora. O "Anywhere in the World" do We Work Remotely conta como "conferir o país", porque em 22/12/2026 ele também estava em vagas cujo texto só aceita EUA e Canadá. A página filtra por alcance e por vagas cujo texto cita scraping ou crawling. Também desde 22/12/2026: Tavily, YipitData, Similarweb e ZoomInfo (Greenhouse), Perplexity e SEON (Ashby), que têm vagas de coleta de dados, nenhuma aberta ao Brasil nesse dia. A SearchApi (Ashby) e o site de carreiras da Oxylabs, lido pelo sitemap, entraram no mesmo dia e contratam engenheiros de scraping no Brasil. A busca lê todos os locais que a vaga aceita, não só o principal: a SearchApi põe a Lituânia primeiro e o Brasil entre os outros. Por padrão a página mostra só as vagas em que scraping é a função, pelo título, porque empresas que vendem dados da web citam scraping em todas as vagas. A Jobgether é consultada pela API pública dela para assistentes de vagas, com oito termos de scraping, só para vagas que aceitam o Brasil e publicadas nos últimos 90 dias. A API não traz a descrição, então o "Anywhere" dela conta como "conferir o país", e as vagas já lidas no site da empresa são descartadas. A Joom (Workable), cuja equipe da JoomPulse faz scraping de marketplaces, também entrou.
- **Fora por plataforma:** Neoway usa a Gupy; Semantix usa a InHire, que não tem API pública documentada. Escavador, Digesto, Idwall, Infosimples, Webmotors, Turivius, Datarisk, Unico e ClearSale não mostraram a plataforma no HTML da página de carreiras (ou bloquearam o acesso).
- **Gupy, fora:** os termos de uso (versão de 01/07/2026) proíbem "agregar, copiar ou duplicar partes do Gupy Recrutamento e Seleção, incluindo oportunidades de trabalho expiradas".

A página gerada embute o perfil e fica em `data/`, fora do git.

### Comportamento das APIs (conferido em 16/12/2026)

- **Ashby** `api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true`: devolve `{"jobs": [...]}`. Board inexistente dá HTTP 404 com corpo `Not Found`.
- **Lever** `api.lever.co/v0/postings/{board}?mode=json`: devolve uma lista, que pode vir vazia. Board inexistente dá 404 com `{"ok": false, "error": "Document not found"}`.
- **Himalayas** `himalayas.app/jobs/api?limit=20&cursor=...`: feed geral com `totalCount` acima de 124 mil. O offset está depreciado e o cursor é o caminho indicado (campo `comments` da resposta). O `applicationLink` aponta para o próprio Himalayas, então a deduplicação com Ashby/Lever não pode usar a URL.

## Licença

O código está sob a [licença MIT](LICENSE). Os títulos de vagas nos gabaritos (`dedup/`, `extraction/`) vêm dos anúncios públicos das empresas e não são cobertos pela licença MIT.

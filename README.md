# pipeline-vagas

[Leia em português](README.pt-BR.md)

Collects job postings from several sources, merges the same job coming from different sources, extracts the requirements with an LLM and loads everything into a warehouse with dimensional modeling.

## Stages

| # | Stage | Tool | Status |
|---|-------|------|--------|
| 1 | Raw collection (Ashby, Lever, Himalayas) | Scrapy → JSONL in `data/raw` | done |
| 2 | Staging and modeling (stg → int → marts) | DuckDB + dbt | done (without `dim_skill`, which depends on stage 4) |
| 3 | Deduplication: postings → jobs, inside the ATS and between the ATS and Himalayas | Python + dbt | done |
| 4 | Requirement extraction (skills, years of experience, education) | Claude Haiku 5.5 (Batch API); local Llama 3.1 8B as an alternative | done |
| 5 | Orchestration (assets, daily schedule, checks) | Dagster | done |
| 6 | Matching a resume against the jobs, with a results page | DuckDB + HTML | done |

## Collection

```
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt
.venv/Scripts/scrapy crawl ashby
.venv/Scripts/scrapy crawl lever
.venv/Scripts/scrapy crawl himalayas    # HIMALAYAS_MAX_PAGES (default 5 = 100 jobs)
```

Boards are in `companies.yaml`. Each run writes two files per source:

- `<run_id>_<spider>_jobs.jsonl`: the raw payload of each job, plus `source`, `board`, `source_id` and `collected_at`
- `<run_id>_<spider>_status.jsonl`: one record per board (or Himalayas page) with `status` = `ok` | `empty` | `error` | `company_not_found`

A board that failed does not become "0 jobs": it is recorded as `error`, with the reason.

The JSONL is split only by `\n`. The job texts carry U+2028 inside the strings, so Python's `str.splitlines()` breaks the reading: use `split("\n")` or a JSONL reader.

## Warehouse (dbt + DuckDB)

```
cd warehouse
PYTHONIOENCODING=utf-8 ../.venv/Scripts/dbt build --profiles-dir .
```

The database is `data/jobs.duckdb`. To point elsewhere: `JOBS_DUCKDB=<file>` and `--vars "{raw_dir: '<raw folder>'}"`.

I use dbt v1 (`dbt-core` + `dbt-duckdb`, Apache 2.0). v2 also supports DuckDB, but the v2 `dbt` package has a proprietary license, and `dagster-dbt` support for v2 was not confirmed in the documentation on 2026-12-16.

| Model | Grain |
|---|---|
| `stg_ashby__job`, `stg_lever__job`, `stg_himalayas__job` | one posting, in the latest collection, with the first and last time it was seen |
| `stg_collect__status` | one collection status record |
| `int_posting` | one posting per source, with the columns the three share |
| `fct_job_posting` | one job posting in one source |
| `dim_company` | one company (slug) |
| `fct_collection_board` | one collection run × board |
| `fct_job`, `brg_posting_job` | one job; bridge posting → job (deduplication) |
| `fct_job_requirement`, `brg_job_skill`, `dim_skill` | requirements per job; job × skill; one normalized skill (extraction) |

Values the staging layer does not know are not forced into any category: they come out as `unknown:<value>` and fail `accepted_values`. The `company_board` seed links an ATS board to its company. Salary stays in its original period (year, month, hour…), with no conversion.

Mutation-tested on 2026-12-16: 13 changes to the raw data (unknown workplace, employment type and salary period, two salary components, minimum above maximum, missing title, date and company); each one failed at least one test.

## Deduplication

```
cd warehouse && ../.venv/Scripts/dbt build --profiles-dir . --exclude tag:dedup
cd .. && .venv/Scripts/python -m dedup.run data/jobs.duckdb
cd warehouse && ../.venv/Scripts/dbt build --profiles-dir . --select tag:dedup
.venv/Scripts/python -m dedup.evaluate data/jobs.duckdb   # compares with the gold sets
.venv/Scripts/python -m pytest tests
```

**Job** = postings from the same company with the same title, the same country and the same text. tsmg, for example, posts "AI/ML Data Contributor" 78 times on Lever, once per US city, with the same description, and Himalayas shows one per country. Picking "the pair" among the 78 makes no sense, so the result is a group, not a pair.

1. **ATS groups:** same board, equal normalized title, equal ISO country and description Jaccard (5-word shingles) ≥ 0.9.
2. **Himalayas:** the posting looks for ATS groups from the same company with an equal title, a cut title (Himalayas cuts near 80 characters) or a contained title with at most 1 extra word, in that order of priority. The ATS country must be in the Himalayas country list, and the shorter text must be ≥ 90% contained in the longer one (at least 10 shingles).
3. **Decision:** one compatible group → `same_job`. More than one → `ambiguous`, and nothing is merged; this is the case of regional jobs ("EMEA market") with postings in several countries. None → `no_match`. Without a description on one side there is no text evidence, so nothing is merged.

Why the fuzzy title score is not used: between "Data Verification Assistant with Chinese language" and "... with Danish language" it goes above 0.9, and the differing word is exactly the one that tells the jobs apart.

Result on 2026-12-16: 11,873 postings → 9,721 jobs; 332 jobs bring Himalayas and an ATS together (everai 57, tsmg 274, gofluent 1).

**Evaluation** (`dedup/gold*.csv`, labeled by me reading the postings; human review pending):

| Gold set | Postings | Precision | Recall |
|---|---|---|---|
| Random: a drawn sample, without the postings I looked at while tuning the rules | 87 (50 pairs, 37 without a pair) | 1.0 | 1.0 |
| Hard: the cases that motivated the rules | 26 (19 pairs, 3 ambiguous, 2 without evidence, 2 undetermined) | 1.0 | 1.0 |

The random set only has "easy" pairs: the sample follows the real distribution, and almost every pair has an equal title, country and text. That is why the hard set exists. Each rule fails at least one of its cases when it is removed:

| Version | Random | Hard |
|---|---|---|
| No country check | R 0.70 | R 0.79 |
| Title by fuzzy score ≥ 0.9 only | R 0.92 | R 0.53 |
| No description comparison | — | P 0.90 |
| Jaccard instead of overlap | — | R 0.74 |

Known limits: only 7 companies show up in both sources; no Ashby × Lever pair; mercor has 790 jobs on Himalayas and none with a pair (the sets do not intersect). zoox (title "Staff" × "Senior/Staff", rewritten text) was left `undetermined`.

## Requirement extraction

Default provider: **Claude Haiku 5.5 through the Message Batches API** (`extraction/batch.py`, key `ANTHROPIC_API_KEY` in `.env`). No-cost alternative: **llama3.1:8b on Ollama** (`extraction/run.py`). Both use the same prompt, the same schema and the same evidence check, and write the same format to `data/extraction/*.jsonl`. dbt uses the latest extraction of each job.

```
.venv/Scripts/python -m extraction.batch run data/jobs.duckdb      # sends the pending jobs and collects at the end
.venv/Scripts/python -m extraction.batch collect data/jobs.duckdb <batch_id> --errors-only   # collects again at no cost
.venv/Scripts/python -m extraction.revalidate data/jobs.duckdb     # reapplies the check to the stored answers, at no cost
```

**Skill names:** in `dim_skill`, the key is the normalized spelling (lowercase, no accents and no punctuation, keeping letters of any alphabet): "Node.js" = "nodejs", "inglés" = "inglês". Synonyms come from the `skill_alias` seed: 95 aliases, all checked against the data, such as "MS Excel" → Excel, "Deutsch" → German and "Google Cloud" → GCP. Acronyms with a slash (CI/CD, A/B, UI/UX, TCP/IP) are not split; before that, "A/B testing" became the skill "A", which showed up in 40 companies. Result on 2026-12-16: from 26,141 down to 25,716 skills. Most requested by number of companies: English 398, Excel 287, Python 241, CRM 213, Microsoft Office 202, SQL 201, AI 193, AWS 192.

**Full run on 2026-12-16:** a batch of 9,713 jobs finished in about 10 minutes and cost US$ 3.07 (plus US$ 0.0009 for the test batch). Result:
- 9,716 jobs `ok` and 6 `no_text`;
- 95,029 job × skill pairs, 26,141 distinct skills;
- 332 jobs first came back as errors: the model listed more than 25 skills and the local schema rejected the whole answer. I removed the limit and collected them again at no cost.

| Test gold set (10 jobs) | Coverage | Precision | Years |
|---|---|---|---|
| llama3.1:8b | 0.60 | 0.57 | 9/10 |
| Haiku 5.5, pilot | 0.85 | 0.78 | 10/10 |
| Haiku 5.5, production batch | 0.83 | 0.82 | 10/10 |
| Haiku 5.5, `recurring` skills only | 0.62 | 0.86 | 10/10 |

### Local Llama

```
ollama pull llama3.1:8b
.venv/Scripts/python -m extraction.run data/jobs.duckdb            # resumes where it stopped
.venv/Scripts/python -m extraction.evaluate data/jobs.duckdb extraction/gold_test.json [ollama|claude]
```

Each job (the representative posting of `fct_job`) goes to `llama3.1:8b` with the output restricted to a JSON schema. The result is written to `data/extraction/llama3.1-8b_v3.jsonl`, append-only, so DuckDB is not locked for hours.

**What makes it into the result:**
- **Skill:** only with evidence. The model quotes the passage; the passage must be in the job text and the name must be in the passage. Lists ("Python, PyTorch and Hugging Face") are split, and each item needs its own evidence. Degrees, years, driver's licenses and personality traits are discarded. What was rejected is written down with the reason.
- **Years of experience:** the number must be in the quoted passage.
- **Seniority:** comes from the title, by rule, only when there is an explicit word (Senior, SSr, Lead, Manager...). The model got 5 of 10 right; it marked `mid` on "Mid-Market".
- **Guard against silent truncation:** a prompt longer than `num_ctx - num_predict` is an error, because Ollama cuts the start of the prompt without warning. A cut answer and JSON outside the schema are errors too, written down with the reason.

**Evaluation on 2026-12-16** (`extraction/gold_*.json`, labeled by me reading the jobs; human review pending):

| Gold set | Jobs | Coverage | Precision | Years | Seniority |
|---|---|---|---|---|---|
| Tuning: used to write the prompt and the rules | 10 | 0.60 | 0.75 | 10/10 | 10/10 |
| Test: labeled before running the model | 10 | 0.60 | 0.57 | 9/10 | 10/10 (all `not_stated`) |

**Model comparison on the same 20 pilot jobs (prompt v2):** `llama3.2` 3B kept 23% of the skills and captured years in 2 jobs; `llama3.1:8b` kept 68% and captured years in 9. With `num_ctx` 16384, the 8B ran 8% on the CPU and took ~15 s per job; with 8192 it runs 100% on the GPU (RTX 3070, 8 GB) and takes ~7 s, which comes to about 19 h for the 9,721 jobs.

**Llama limits:** precision of 0.57 outside the tuning set, with noise from generic items ("technical fluency", "Customer Service"). On the RTX 3070 generation dropped from 48 to 20 tokens/s with other programs using the GPU, which would mean about 2 days for all the jobs.

## Orchestration (Dagster)

```
set DAGSTER_HOME=%CD%\.dagster        (PowerShell: $env:DAGSTER_HOME="$PWD\.dagster")
.venv/Scripts/dagster dev -m orchestration.definitions      # UI at http://localhost:3000
```

There are 23 assets (counted on 2026-12-21), ordered by their dependencies:

```
collect/{ashby,lever,himalayas,himalayas_company}  (Scrapy)
  -> dbt_base        (dbt build without the dedup and extraction tags)
  -> dedup/*         (dedup.run)
  -> dbt_dedup       (fct_job, brg_posting_job)
  -> extraction/requirements_jsonl  (Claude Batch API by default; EXTRACTION_PROVIDER=ollama for llama3.1:8b)
  -> dbt_extraction  (fct_job_requirement, brg_job_skill, dim_skill)
```

- The `daily_pipeline` job runs every asset at 06:00 (America/Sao_Paulo).
- Each collection has the `no_board_with_error` check, with warning severity. The asset fails if the collection brings no jobs.
- The dbt tests show up as asset checks.
- The staging models that read files (collection and extraction JSONL) are linked to the Python assets by `orchestration.definitions.Translator`.
- protobuf is pinned below 7 and `grpcio-health-checking` at 1.80.1: dbt-core 1.12 requires protobuf < 7, and the `grpcio-health-checking` 1.86 that Dagster installs requires protobuf ≥ 7.35 (checked on 2026-12-16).

**Stable job key:** on every run, the group inherits the previous key that most of its postings had (`dedup.grouping.stabilize`). That way a new posting does not change the key and does not force the paid extraction to be redone. The job's representative (`fct_job.representative_key`) is chosen separately: an ATS posting before Himalayas, then the smallest key.

## Job radar (matching against a resume)

```
# profile/profile.json (outside git): skills, years of experience, accepted seniorities, country
.venv/Scripts/python -m analysis.match data/jobs.duckdb profile/profile.json data/analysis/match.json
.venv/Scripts/python -m analysis.focused_search profile/profile.json data/analysis/focused_himalayas.json   # optional
.venv/Scripts/python -m analysis.broad_search data/jobs.duckdb profile/profile.json data/analysis/broad_search.json   # optional
.venv/Scripts/python -m analysis.render_page data/analysis/match.json data/analysis/job_radar.html
```

Nothing here calls a paid API.

- **Score of each job:** weight of the job's skills that the profile has ÷ (weight of all of them + smoothing).
  - The weight is the skill's rarity among companies, `log(C / companies that ask for it)`. A required skill weighs 1 and a preferred one 0.5.
  - The smoothing keeps a job with 3 generic skills from ranking above jobs with 12 in common.
  - Spoken languages do not count in favor.
- **Filters:** location (accepts the profile's country or is remote with no country), seniority from the title, minimum years and at least 3 skills in common.
- **Gaps:** required skills missing from the profile, counted by company among the 300 jobs with the highest score.
- **Direct search (`focused_search`):** queries the Himalayas search with terms from one field (here, scraping and crawling) and counts the profile skills in the job text, without model extraction. It exists because the board sample may have no jobs in the field: on 2026-12-16, none of the 39 jobs that asked for scraping was a scraping job. The title "reverse engineer" only counts when the job text talks about scraping or anti-bot; on 2026-12-21 that brought two Zyte jobs, and "bot detection" in the title brought one from Bright Data.
- **Brazilian companies (`broad_search`):** collects the public Greenhouse API of 14 Brazilian companies (Arco, BTG Pactual, Stone, C6 Bank, XP, QuintoAndar, Inter, Wellhub, EBANX, VTEX, Jusbrasil, Wildlife, Blip, RD Station) and the issues from the last 120 days of job repositories on GitHub (backend-br, soujava, frontendbr, CocoaHeadsBrasil, datascience-br). Also Nubank and Belvo (Ashby), Kavak (Lever), Serasa Experian (SmartRecruiters, Brazil only) and BigDataCorp (Workable), found through the links on their careers pages. On 2026-12-16 that came to 1,768 jobs. Since 2026-12-21, also companies that sell scraping: Zyte (Workable), Apify, Exa and Firecrawl (Ashby) and ZenRows (Greenhouse), with the platform checked through each one's API. In that day's search they had 121 jobs, none with Brazil or Latin America in the location; they are there to flag when they open one. Also two anti-bot companies: Fingerprint (Greenhouse), whose job texts say it hires remotely "from almost any country", and HUMAN Security (Ashby). In the 2026-12-21 search they had 11 and 9 jobs. It ranks by the weight of the profile skills that show up in the text, with no model.
- **International boards (`open_boards`, called by `broad_search`):** the last 5 monthly "Who is hiring?" threads on Hacker News, through the public Algolia API, and the RSS feeds of We Work Remotely, whose terms had no clause against automated reading on 2026-12-22. Each job gets a reach: Brazil or Latin America, worldwide, remote with the country to be checked, or outside. We Work Remotely's "Anywhere in the World" counts as "check the country", because on 2026-12-22 it was also on jobs whose text only accepts the US and Canada. The page filters by reach and by jobs whose text mentions scraping or crawling. Also since 2026-12-22: Tavily, YipitData, Similarweb and ZoomInfo (Greenhouse), Perplexity and SEON (Ashby), which have data collection jobs, none of them open to Brazil on that day. SearchApi (Ashby) and the Oxylabs careers site, read through its sitemap, were added on the same day and do hire scraping engineers in Brazil. All the locations a job accepts are read, not only the main one: SearchApi lists Lithuania first and Brazil among the others. By default the page shows only the jobs where scraping is the role, judged by the title, because companies that sell web data mention scraping in every opening. Jobgether is searched through its public API for job assistants, with eight scraping terms, only for jobs that accept Brazil and were posted in the last 90 days. The API gives no description, so its "Anywhere" counts as "check the country", and jobs already read from the company board are dropped. Joom (Workable), whose JoomPulse team scrapes marketplaces, was added too.
- **Left out by platform:** Neoway uses Gupy; Semantix uses InHire, which has no documented public API. Escavador, Digesto, Idwall, Infosimples, Webmotors, Turivius, Datarisk, Unico and ClearSale did not show the platform in the HTML of their careers page (or blocked access).
- **Gupy, left out:** its terms of use (version of 2026-07-01) forbid aggregating, copying or duplicating parts of the service, including expired job openings.

The generated page embeds the profile and stays in `data/`, outside git.

### API behavior (checked on 2026-12-16)

- **Ashby** `api.ashbyhq.com/posting-api/job-board/{board}?includeCompensation=true`: returns `{"jobs": [...]}`. A board that does not exist gives HTTP 404 with the body `Not Found`.
- **Lever** `api.lever.co/v0/postings/{board}?mode=json`: returns a list, which may be empty. A board that does not exist gives 404 with `{"ok": false, "error": "Document not found"}`.
- **Himalayas** `himalayas.app/jobs/api?limit=20&cursor=...`: general feed with `totalCount` above 124 thousand. The offset is deprecated and the cursor is the recommended path (the `comments` field of the response). `applicationLink` points to Himalayas itself, so deduplication with Ashby/Lever cannot use the URL.

## License

The code is under the [MIT license](LICENSE). The job titles in the gold sets (`dedup/`, `extraction/`) come from the companies' public postings and are not covered by the MIT license.

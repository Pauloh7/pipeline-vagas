# pipeline-vagas

[![CI](https://github.com/Pauloh7/pipeline-vagas/actions/workflows/ci.yml/badge.svg)](https://github.com/Pauloh7/pipeline-vagas/actions/workflows/ci.yml)

*[Leia em português](README.pt-BR.md)*

A data pipeline that collects job postings from three sources, joins the repeated ones, reads the requirements of each
job with an LLM and loads everything into a DuckDB warehouse. It answers a simple question: **what do companies ask for?**

**[See the results](https://pauloh7.github.io/pipeline-vagas/)**

[<picture><source media="(prefers-color-scheme: dark)" srcset="docs/rank-dark.svg"><img src="docs/rank-light.svg" alt="The ten most requested skills. Counting jobs, Gmail is second. Counting companies, it is not in the first ten."></picture>](https://pauloh7.github.io/pipeline-vagas/)

*11,874 postings from 1,751 companies, collected on 2026-12-16. Source: [`docs/results.json`](docs/results.json), written
from the warehouse by [`analysis/results.py`](analysis/results.py).*

## What it found

All the counts are in [`docs/results.json`](docs/results.json) and are from the collection of 2026-12-16.

- **Counting jobs misleads.** Gmail is the 2nd most requested skill by number of jobs and the 509th by number of
  companies: 1,440 of its 1,450 jobs come from a single company (`example`). Demand here is counted by company.
- **Python is the first programming language**, asked for by 241 companies. JavaScript comes next, with 116
  (`by_category`).
- **Data engineer jobs ask for Python and SQL first**, both at 22 of 28 companies (`data_engineer`). It is a small
  sample: 38 jobs.

This is not the whole job market. It covers the boards of 17 companies and a part of the Himalayas feed, which lists remote
jobs. The page has counts only, with no postings.

## How it works

```mermaid
flowchart LR
  A[Ashby, Lever, Himalayas] -->|Scrapy| B[Raw JSONL]
  B -->|dbt| C[Postings]
  C -->|Python| D[Jobs]
  D -->|Claude Haiku| E[Requirements]
  E -->|dbt| F[Skills by job and company]
```

Dagster runs the stages in order, every day at 06:00 when it is on.

| Stage | What keeps it honest |
|---|---|
| Collection | A board that failed is recorded as an error, never as "0 jobs". |
| Warehouse | A value the models do not know fails a dbt test. It is not forced into a category. |
| Joining repeated postings | Title, country and text must match. If more than one job fits, nothing is joined. |
| Requirements | A skill is kept only if the model quotes the passage, and the passage is in the posting. |

On 2026-12-16, reading 9,713 jobs took about 10 minutes in one batch and cost US$ 3.07. On the 10 jobs of
[`gold_test.json`](extraction/gold_test.json), labeled before the run, the model found 83% of the skills, and 82% of what
it listed was right. Those labels have not had a human review yet. The full tables are in
[How it works](docs/how-it-works.md#requirement-extraction).

## Tests

[`tests/test_warehouse.py`](tests/test_warehouse.py) runs the whole path on a small sample of invented companies: raw
files, dbt, joining, evidence check and results page. It then damages one posting in nine ways, such as an unknown salary
period, a missing title or a text cut short, and each one must fail the dbt test written for it. The CI runs it on every push.

## Run it

Python 3.12. The tests need no API key:

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # Linux and macOS: .venv/bin/pip
.venv/Scripts/python -m pytest
```

For the real pipeline, put `ANTHROPIC_API_KEY` in `.env` (the extraction is paid) or use Ollama for free. The commands of
each stage are in [How it works](docs/how-it-works.md). To write the public page from the warehouse:

```bash
.venv/Scripts/python -m analysis.results data/jobs.duckdb docs
```

## More

- [How it works](docs/how-it-works.md): each stage, the measurements and the known limits
- [Job radar](docs/job-radar.md): matching the jobs against a resume

## License

The code is under the [MIT license](LICENSE). The job titles in the gold sets (`dedup/`, `extraction/`) come from the companies' public postings and are not covered by the MIT license.

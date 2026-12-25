"""Pipeline orchestration in Dagster.

Order (from the asset dependencies):
  collect (Scrapy) -> dbt without dedup/extraction -> dedup (Python)
  -> dbt dedup -> extraction (Claude batch or local Llama) -> dbt extraction

Usage:
  dagster dev -m orchestration.definitions                 # UI at http://localhost:3000
  dagster asset materialize -m orchestration.definitions --select '*'
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import dagster as dg
from dagster_dbt import DagsterDbtTranslator, DbtCliResource, DbtProject, dbt_assets

ROOT = Path(__file__).resolve().parent.parent
WAREHOUSE = ROOT / "warehouse"
DB = ROOT / "data" / "jobs.duckdb"
RAW = ROOT / "data" / "raw"
PYTHON = sys.executable
# dbt from the same venv; the venv does not need to be on the PATH
DBT = next((str(p) for p in (Path(PYTHON).parent / "dbt.exe", Path(PYTHON).parent / "dbt") if p.exists()), "dbt")

dbt_project = DbtProject(project_dir=WAREHOUSE, profiles_dir=WAREHOUSE)
dbt_project.prepare_if_dev()

SPIDERS = {"ashby": "ashby", "lever": "lever", "himalayas": "himalayas", "himalayas_company": "himalayas"}


def _run(cmd: list[str], context: dg.AssetExecutionContext, cwd: Path = ROOT) -> None:
    """Runs a process and forwards its output to the Dagster log; exit code != 0 is a failure."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    for line in proc.stdout:
        context.log.info(line.rstrip())
    if proc.wait() != 0:
        raise dg.Failure(f"{' '.join(cmd)} exited with code {proc.returncode}")


def _latest_status(source: str, spider: str) -> list[dict]:
    files = sorted(RAW.glob(f"{source}/dt=*/*_{spider}_status.jsonl"), key=lambda p: p.name)
    if not files:
        raise dg.Failure(f"no status file for the {spider} collection")
    return [json.loads(line) for line in files[-1].read_text(encoding="utf-8").split("\n") if line.strip()]


def _collect_asset(spider: str, source: str):
    @dg.asset(key=["collect", spider], group_name="collect", kinds={"scrapy"},
              description=f"scrapy crawl {spider} -> data/raw/{source}/",
              check_specs=[dg.AssetCheckSpec("no_board_with_error", asset=["collect", spider])])
    def _collect(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
        _run([PYTHON, "-m", "scrapy", "crawl", spider, "-L", "WARNING"], context)
        records = _latest_status(source, spider)
        by_status: dict[str, int] = {}
        for r in records:
            by_status[r["status"]] = by_status.get(r["status"], 0) + 1
        jobs = sum(r["job_count"] for r in records)
        if jobs == 0:
            raise dg.Failure(f"collection {spider} brought no jobs: {by_status}")
        errors = [f"{r['board']}: {r['detail']}" for r in records if r["status"] == "error"]
        return dg.MaterializeResult(
            metadata={"jobs": jobs, "records_by_status": by_status, "errors": errors[:20]},
            check_results=[dg.AssetCheckResult(
                check_name="no_board_with_error", passed=not errors, severity=dg.AssetCheckSeverity.WARN,
                metadata={"error_count": len(errors)},
            )],
        )

    _collect.__name__ = f"collect_{spider}"
    return _collect


collections = [_collect_asset(spider, source) for spider, source in SPIDERS.items()]


class Translator(DagsterDbtTranslator):
    """Links the staging models to the Python assets that write the files they read."""

    DEPS = {
        "stg_ashby__job": [["collect", "ashby"]],
        "stg_lever__job": [["collect", "lever"]],
        "stg_himalayas__job": [["collect", "himalayas"], ["collect", "himalayas_company"]],
        "stg_collect__status": [["collect", s] for s in SPIDERS],
        "stg_extraction__requirement": [["extraction", "requirements_jsonl"]],
    }

    def get_asset_spec(self, manifest, unique_id, project):
        spec = super().get_asset_spec(manifest, unique_id, project)
        name = manifest.get("nodes", {}).get(unique_id, {}).get("name")
        if name in self.DEPS:
            spec = spec.merge_attributes(deps=[dg.AssetKey(k) for k in self.DEPS[name]])
        return spec


@dbt_assets(manifest=dbt_project.manifest_path, project=dbt_project, dagster_dbt_translator=Translator(),
            exclude="tag:dedup tag:extraction", name="dbt_base")
def dbt_base(context: dg.AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


@dg.multi_asset(
    specs=[
        dg.AssetSpec(["dedup", "posting_group"], deps=["int_posting", "dim_company"], group_name="dedup", kinds={"python", "duckdb"}),
        dg.AssetSpec(["dedup", "himalayas_decision"], deps=["int_posting", "dim_company"], group_name="dedup", kinds={"python", "duckdb"}),
    ],
    description="python -m dedup.run: groups postings into jobs",
)
def dedup(context: dg.AssetExecutionContext):
    from dedup.run import run

    r = run(str(DB))
    context.log.info(str(r))
    for key in (["dedup", "posting_group"], ["dedup", "himalayas_decision"]):
        yield dg.MaterializeResult(asset_key=key, metadata={"postings": r["postings"], "jobs": r["groups"], "decisions": r["decisions"]})


@dbt_assets(manifest=dbt_project.manifest_path, project=dbt_project, dagster_dbt_translator=Translator(),
            # without the exclude, dbt also picks the test that links the extraction to
            # fct_job, and on a new database that table does not exist yet
            select="tag:dedup", exclude="tag:extraction", name="dbt_dedup")
def dbt_dedup(context: dg.AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


# claude (default): Claude Haiku 5.5 Batch API, key in .env. ollama: local llama3.1:8b, no cost.
EXTRACTION_PROVIDER = os.environ.get("EXTRACTION_PROVIDER", "claude")


@dg.asset(key=["extraction", "requirements_jsonl"], deps=["fct_job"], group_name="extraction",
          kinds={"anthropic" if EXTRACTION_PROVIDER == "claude" else "ollama"},
          description="requirements of the jobs not extracted yet: Claude Batch API (default) or local llama3.1:8b")
def extraction(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    if EXTRACTION_PROVIDER == "claude":
        _run([PYTHON, "-m", "extraction.batch", "run", str(DB)], context)
    else:
        _run([PYTHON, "-m", "extraction.run", str(DB)], context)
    counts: dict[str, int] = {}
    for path in (ROOT / "data" / "extraction").glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").split("\n"):
            if line.strip():
                s = json.loads(line)["status"]
                counts[s] = counts.get(s, 0) + 1
    return dg.MaterializeResult(metadata={"lines_by_status": counts})


@dbt_assets(manifest=dbt_project.manifest_path, project=dbt_project, dagster_dbt_translator=Translator(),
            select="tag:extraction", name="dbt_extraction")
def dbt_extraction(context: dg.AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


pipeline = dg.define_asset_job("daily_pipeline", selection=dg.AssetSelection.all())

defs = dg.Definitions(
    assets=[*collections, dbt_base, dedup, dbt_dedup, extraction, dbt_extraction],
    jobs=[pipeline],
    schedules=[dg.ScheduleDefinition(job=pipeline, cron_schedule="0 6 * * *", execution_timezone="America/Sao_Paulo")],
    resources={"dbt": DbtCliResource(project_dir=dbt_project, profiles_dir=WAREHOUSE, dbt_executable=DBT)},
)

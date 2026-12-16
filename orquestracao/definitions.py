"""Orquestração do pipeline no Dagster.

Ordem (pelas dependências dos assets):
  coleta (Scrapy) -> dbt sem dedup/extração -> deduplicação (Python)
  -> dbt dedup -> extração (Llama local) -> dbt extração

Uso:
  dagster dev -m orquestracao.definitions                 # interface em http://localhost:3000
  dagster asset materialize -m orquestracao.definitions --select '*'
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import dagster as dg
from dagster_dbt import DagsterDbtTranslator, DbtCliResource, DbtProject, dbt_assets

RAIZ = Path(__file__).resolve().parent.parent
ARMAZEM = RAIZ / "armazem"
DB = RAIZ / "data" / "vagas.duckdb"
RAW = RAIZ / "data" / "raw"
PYTHON = sys.executable
# o dbt do mesmo venv; o venv não precisa estar no PATH
DBT = next((str(p) for p in (Path(PYTHON).parent / "dbt.exe", Path(PYTHON).parent / "dbt") if p.exists()), "dbt")

projeto_dbt = DbtProject(project_dir=ARMAZEM, profiles_dir=ARMAZEM)
projeto_dbt.prepare_if_dev()

ESPIDERES = {"ashby": "ashby", "lever": "lever", "himalayas": "himalayas", "himalayas_empresa": "himalayas"}


def _rodar(cmd: list[str], context: dg.AssetExecutionContext, cwd: Path = RAIZ) -> None:
    """Roda um processo e repassa a saída para o log do Dagster; código != 0 é falha."""
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    for linha in proc.stdout:
        context.log.info(linha.rstrip())
    if proc.wait() != 0:
        raise dg.Failure(f"{' '.join(cmd)} terminou com código {proc.returncode}")


def _ultimo_status(fonte: str, spider: str) -> list[dict]:
    arquivos = sorted(RAW.glob(f"{fonte}/dt=*/*_{spider}_status.jsonl"), key=lambda p: p.name)
    if not arquivos:
        raise dg.Failure(f"nenhum arquivo de status da coleta {spider}")
    return [json.loads(l) for l in arquivos[-1].read_text(encoding="utf-8").split("\n") if l.strip()]


def _asset_coleta(spider: str, fonte: str):
    @dg.asset(key=["coleta", spider], group_name="coleta", kinds={"scrapy"},
              description=f"scrapy crawl {spider} -> data/raw/{fonte}/",
              check_specs=[dg.AssetCheckSpec("sem_board_com_erro", asset=["coleta", spider])])
    def _coleta(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
        _rodar([PYTHON, "-m", "scrapy", "crawl", spider, "-L", "WARNING"], context)
        status = _ultimo_status(fonte, spider)
        por_situacao: dict[str, int] = {}
        for s in status:
            por_situacao[s["situacao"]] = por_situacao.get(s["situacao"], 0) + 1
        vagas = sum(s["qtd_vagas"] for s in status)
        if vagas == 0:
            raise dg.Failure(f"coleta {spider} não trouxe nenhuma vaga: {por_situacao}")
        erros = [f"{s['board']}: {s['detalhe']}" for s in status if s["situacao"] == "erro"]
        return dg.MaterializeResult(
            metadata={"vagas": vagas, "registros_por_situacao": por_situacao, "erros": erros[:20]},
            check_results=[dg.AssetCheckResult(
                check_name="sem_board_com_erro", passed=not erros, severity=dg.AssetCheckSeverity.WARN,
                metadata={"qtd_erros": len(erros)},
            )],
        )

    _coleta.__name__ = f"coleta_{spider}"
    return _coleta


coletas = [_asset_coleta(spider, fonte) for spider, fonte in ESPIDERES.items()]


class Tradutor(DagsterDbtTranslator):
    """Liga os modelos de staging aos assets Python que gravam os arquivos que eles leem."""

    DEPS = {
        "stg_ashby__vaga": [["coleta", "ashby"]],
        "stg_lever__vaga": [["coleta", "lever"]],
        "stg_himalayas__vaga": [["coleta", "himalayas"], ["coleta", "himalayas_empresa"]],
        "stg_coleta__status": [["coleta", s] for s in ESPIDERES],
        "stg_extracao__requisito": [["extracao", "requisitos_jsonl"]],
    }

    def get_asset_spec(self, manifest, unique_id, project):
        spec = super().get_asset_spec(manifest, unique_id, project)
        nome = manifest.get("nodes", {}).get(unique_id, {}).get("name")
        if nome in self.DEPS:
            spec = spec.merge_attributes(deps=[dg.AssetKey(k) for k in self.DEPS[nome]])
        return spec


@dbt_assets(manifest=projeto_dbt.manifest_path, project=projeto_dbt, dagster_dbt_translator=Tradutor(),
            exclude="tag:dedup tag:extracao", name="dbt_base")
def dbt_base(context: dg.AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


@dg.multi_asset(
    specs=[
        dg.AssetSpec(["dedup", "grupo_anuncio"], deps=["int_vaga_unificada", "dim_empresa"], group_name="dedup", kinds={"python", "duckdb"}),
        dg.AssetSpec(["dedup", "decisao_himalayas"], deps=["int_vaga_unificada", "dim_empresa"], group_name="dedup", kinds={"python", "duckdb"}),
    ],
    description="python -m deduplicacao.executar: agrupa anúncios em vagas",
)
def deduplicacao(context: dg.AssetExecutionContext):
    from deduplicacao.executar import executar

    r = executar(str(DB))
    context.log.info(str(r))
    for chave in (["dedup", "grupo_anuncio"], ["dedup", "decisao_himalayas"]):
        yield dg.MaterializeResult(asset_key=chave, metadata={"anuncios": r["anuncios"], "vagas": r["grupos"], "decisoes": r["decisoes"]})


@dbt_assets(manifest=projeto_dbt.manifest_path, project=projeto_dbt, dagster_dbt_translator=Tradutor(),
            select="tag:dedup", name="dbt_dedup")
def dbt_dedup(context: dg.AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


# claude (padrão): Batch API do Claude Haiku 5.5, chave em .env. ollama: llama3.1:8b local, sem custo.
PROVEDOR_EXTRACAO = os.environ.get("EXTRACAO_PROVEDOR", "claude")


@dg.asset(key=["extracao", "requisitos_jsonl"], deps=["fct_vaga"], group_name="extracao",
          kinds={"anthropic" if PROVEDOR_EXTRACAO == "claude" else "ollama"},
          description="requisitos das vagas ainda sem extração: Batch API do Claude (padrão) ou llama3.1:8b local")
def extracao(context: dg.AssetExecutionContext) -> dg.MaterializeResult:
    if PROVEDOR_EXTRACAO == "claude":
        _rodar([PYTHON, "-m", "extracao.lote", "executar", str(DB)], context)
    else:
        _rodar([PYTHON, "-m", "extracao.executar", str(DB)], context)
    contagem: dict[str, int] = {}
    for arq in (RAIZ / "data" / "extracao").glob("*.jsonl"):
        for l in arq.read_text(encoding="utf-8").split("\n"):
            if l.strip():
                s = json.loads(l)["situacao"]
                contagem[s] = contagem.get(s, 0) + 1
    return dg.MaterializeResult(metadata={"linhas_por_situacao": contagem})


@dbt_assets(manifest=projeto_dbt.manifest_path, project=projeto_dbt, dagster_dbt_translator=Tradutor(),
            select="tag:extracao", name="dbt_extracao")
def dbt_extracao(context: dg.AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()


pipeline = dg.define_asset_job("pipeline_diario", selection=dg.AssetSelection.all())

defs = dg.Definitions(
    assets=[*coletas, dbt_base, deduplicacao, dbt_dedup, extracao, dbt_extracao],
    jobs=[pipeline],
    schedules=[dg.ScheduleDefinition(job=pipeline, cron_schedule="0 6 * * *", execution_timezone="America/Sao_Paulo")],
    resources={"dbt": DbtCliResource(project_dir=projeto_dbt, profiles_dir=ARMAZEM, dbt_executable=DBT)},
)

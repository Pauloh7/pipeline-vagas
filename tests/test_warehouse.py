"""Runs the whole warehouse on a small sample: raw JSONL -> dbt -> dedup -> dbt -> results page.

The companies and postings are invented; the shape is the one the three APIs
return. The extraction uses the real evidence check, with no model call.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from analysis import results
from dedup.run import run as run_dedup
from extraction.schema import Requirements, validate

ROOT = Path(__file__).resolve().parent.parent
RUN = "20261216T120000Z"
AT = "2026-12-16T12:00:00+00:00"
DBT = next((str(p) for p in (Path(sys.executable).parent / "dbt.exe", Path(sys.executable).parent / "dbt") if p.exists()), "dbt")

DATA_TEXT = ("You will build and run the pipelines that feed our reports. You write Python and SQL every day, "
             "keep the tests of the warehouse green and talk to the teams that read the numbers.")
FIELD_TEXT = ("You will visit shops in your city and send a short report from each one. You need Gmail and a phone "
              "with a camera, and the visits are planned by you during the week.")
OTHER_TEXT = "We need a person who knows Python to look after a small set of internal tools for the finance team."


def ashby(source_id="a1", **change):
    return {"source": "ashby", "board": "acme", "source_id": source_id, "collected_at": AT, "run_id": RUN, "payload": {
        "title": "Data Engineer", "department": "Data", "location": "São Paulo", "workplaceType": "Remote",
        "address": {"postalAddress": {"addressCountry": "Brazil"}}, "employmentType": "FullTime",
        "compensation": {"summaryComponents": [
            {"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "BRL", "minValue": 100000, "maxValue": 150000}]},
        "publishedAt": "2026-12-01T10:00:00+00:00", "jobUrl": f"https://jobs.example/{source_id}",
        "descriptionPlain": DATA_TEXT, "descriptionHtml": f"<p>{DATA_TEXT}</p>", **change}}


def lever(source_id, city, country="US"):
    return {"source": "lever", "board": "borealis", "source_id": source_id, "collected_at": AT, "run_id": RUN, "payload": {
        "text": "Field Agent", "categories": {"location": city, "commitment": "Part-time"}, "country": country,
        "workplaceType": "onsite", "createdAt": 1796000000000, "hostedUrl": f"https://jobs.example/{source_id}",
        "description": f"<div>{FIELD_TEXT}</div>", "lists": [], "additional": ""}}


def himalayas(source_id, slug, title, text, countries):
    return {"source": "himalayas", "board": "feed", "source_id": source_id, "collected_at": AT, "run_id": RUN, "payload": {
        "companySlug": slug, "companyName": slug.title(), "title": title, "employmentType": "Full Time",
        "locationRestrictions": countries, "seniority": [], "minSalary": None, "maxSalary": None, "salaryPeriod": "annual",
        "pubDate": 1796000000, "expiryDate": 1799000000, "guid": f"https://jobs.example/{source_id}",
        "description": f"<p>{text}</p>"}}


# 8 postings, 4 jobs. Acme's job is on two sites. Borealis has one per city and one
# on Himalayas, all the same job, and another in Canada. Only companies found on two
# sites are grouped (see dedup/pairs.load).
SAMPLE = [
    ashby(),
    himalayas("h1", "acme", "Data Engineer", DATA_TEXT, ["Brazil"]),
    lever("l1", "Austin"), lever("l2", "Boston"), lever("l3", "Denver"), lever("l4", "Toronto", "CA"),
    himalayas("h3", "borealis", "Field Agent", FIELD_TEXT, ["United States"]),
    himalayas("h2", "cobalt", "Internal Tools Developer", OTHER_TEXT, ["Portugal"]),
]


class Warehouse:
    def __init__(self, folder: Path):
        self.db = folder / "jobs.duckdb"
        self.raw = folder / "raw"
        self.extraction = folder / "extraction"
        self.project = folder / "warehouse"
        shutil.copytree(ROOT / "warehouse", self.project, ignore=shutil.ignore_patterns("target", "logs", "*.duckdb"))
        (self.project / "seeds" / "company_board.csv").write_text(
            "source,board,company_slug,company_name\nashby,acme,acme,Acme\nlever,borealis,borealis,Borealis\n", encoding="utf-8")

    def write_raw(self, rows):
        for source in ("ashby", "lever", "himalayas"):
            mine = [r for r in rows if r["source"] == source]
            folder = self.raw / source / "dt=2026-12-16"
            folder.mkdir(parents=True)
            boards = {r["board"] for r in mine}
            status = [{"source": source, "board": b, "status": "ok", "job_count": sum(r["board"] == b for r in mine),
                       "detail": None, "collected_at": AT, "run_id": RUN} for b in sorted(boards)]
            for kind, lines in (("jobs", mine), ("status", status)):
                (folder / f"{RUN}_{source}_{kind}.jsonl").write_text(
                    "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8")

    def dbt(self, *args):
        variables = json.dumps({"raw_dir": self.raw.as_posix(), "extraction_dir": self.extraction.as_posix()})
        env = {**os.environ, "JOBS_DUCKDB": str(self.db), "PYTHONIOENCODING": "utf-8", "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
        return subprocess.run([DBT, "build", "--profiles-dir", ".", "--vars", variables, *args], cwd=self.project, env=env,
                              capture_output=True, text=True, encoding="utf-8")

    def build(self, *args):
        r = self.dbt(*args)
        assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-1000:]

    def rows(self, sql):
        con = duckdb.connect(str(self.db), read_only=True)
        try:
            return con.execute(sql).fetchall()
        finally:
            con.close()

    def write_extraction(self):
        """What the model would answer, passed through the real evidence check."""
        self.extraction.mkdir()
        lines = []
        for key, text in self.rows("""select j.job_key, p.description_text from fct_job j
                                      join int_posting p on p.posting_key = j.representative_key"""):
            quotes = [q for q in ("Python", "SQL", "Gmail") if q in text]
            answer = Requirements(
                skills=[{"evidence": q, "skill": q, "category": "tool", "required": True} for q in quotes]
                + [{"evidence": "ten years of COBOL", "skill": "COBOL", "category": "tool", "required": True}],
                seniority="not_stated", years_evidence=None, min_years_experience=None, education="not_stated")
            lines.append({"job_key": key, "text_hash": "x", "model": "sample", "prompt_version": "v0", "seniority": "not_stated",
                          "extracted_at": AT, "status": "ok", "detail": None, **validate(answer, text),
                          "meta": {"model": "sample", "prompt_version": "v0"}})
        (self.extraction / "sample.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    w = Warehouse(tmp_path_factory.mktemp("sample"))
    w.write_raw(SAMPLE)
    w.build("--exclude", "tag:dedup", "tag:extraction")
    run_dedup(str(w.db))
    w.build("--select", "tag:dedup", "--exclude", "tag:extraction")
    w.write_extraction()
    w.build("--select", "tag:extraction")
    return w


def test_repeated_postings_become_one_job(built):
    assert built.rows("select count(*) from fct_job_posting") == [(8,)]
    jobs = built.rows("""select company_slug, country_text, j.posting_count, source_count
                         from fct_job j join dim_company using (company_key) order by all""")
    assert jobs == [("acme", "Brazil", 2, 2), ("borealis", "CA", 1, 1), ("borealis", "US", 4, 2), ("cobalt", "Portugal", 1, 1)]


def test_a_skill_with_no_quote_in_the_text_is_left_out(built):
    skills = built.rows("select display_name, job_count, company_count from dim_skill order by display_name")
    assert skills == [("Gmail", 2, 1), ("Python", 2, 2), ("SQL", 1, 1)]


def test_results_page(built, tmp_path):
    totals = results.write(str(built.db), str(tmp_path))
    assert (totals["postings"], totals["jobs"], totals["companies"]) == (8, 4, 3)
    assert totals["collected_on"] == "2026-12-16"
    data = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert [(r["name"], r["companies"]) for r in data["by_companies"]] == [("Python", 2), ("Gmail", 1), ("SQL", 1)]
    assert data["data_engineer"]["jobs"] == 1
    # counts only: no company, title or link of a posting is published
    for name in ("results.json", "index.html", "pt.html", "rank-light.svg", "rank-dark.svg"):
        text = (tmp_path / name).read_text(encoding="utf-8")
        for private in ("Borealis", "borealis", "Field Agent", "jobs.example"):
            assert private not in text, f"{private} in {name}"


def _changed(**change):
    rows = copy.deepcopy(SAMPLE)
    rows[0]["payload"].update(change)
    return rows


SALARY = SAMPLE[0]["payload"]["compensation"]["summaryComponents"][0]


def _salary(*components):
    return _changed(compensation={"summaryComponents": list(components)})


def _board_without_company():
    rows = copy.deepcopy(SAMPLE)
    rows[0]["board"] = "unknown-board"
    return rows


@pytest.mark.parametrize("rows, failing_test", [
    pytest.param(_changed(workplaceType="Moon"), "accepted_values_int_posting_workplace", id="unknown workplace"),
    pytest.param(_changed(employmentType="Gig"), "accepted_values_int_posting_employment_type", id="unknown employment type"),
    pytest.param(_salary({**SALARY, "interval": "2 YEAR"}), "accepted_values_int_posting_salary_period", id="unknown salary period"),
    pytest.param(_salary(SALARY, SALARY), "accepted_values_int_posting_salary_component_count", id="two salaries"),
    pytest.param(_salary({**SALARY, "minValue": 900000}), "salary_min_above_max", id="minimum above maximum"),
    pytest.param(_changed(title=None), "not_null_int_posting_title", id="no title"),
    pytest.param(_changed(publishedAt=None), "not_null_int_posting_published_at", id="no date"),
    pytest.param(_changed(descriptionPlain="Short."), "description_lost", id="text cut"),
    pytest.param(_board_without_company(), "board_missing_from_seed", id="board without a company"),
])
def test_dbt_catches_a_damaged_posting(tmp_path, rows, failing_test):
    w = Warehouse(tmp_path)
    w.write_raw(rows)
    r = w.dbt("--exclude", "tag:dedup", "tag:extraction")
    assert r.returncode != 0, "the damaged posting went through"
    failed = [line for line in r.stdout.splitlines() if "FAIL" in line]
    assert any(failing_test in line for line in failed), r.stdout[-3000:]

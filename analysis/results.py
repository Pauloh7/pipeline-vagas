"""Public results page and README chart, built from the warehouse.

Usage: python -m analysis.results data/jobs.duckdb docs

Writes counts only: no posting, title, link or company name leaves the
warehouse. Files: results.json, index.html, pt.html, rank-light.svg and
rank-dark.svg.
"""
import json
import sys
from html import escape
from pathlib import Path

import duckdb

TEMPLATE = Path(__file__).with_name("results.html")
TOP = 10
PER_CATEGORY = 15
# A skill asked for by fewer companies than this share is marked on the ranking.
FEW_COMPANIES_SHARE = 0.01
CATEGORIES = ["programming_language", "database", "platform", "framework", "tool", "methodology", "spoken_language"]
DATA_ENGINEER = r"\bdata engineer|\bengenheir[oa] de dados"

_SKILL = "display_name as name, category, job_count as jobs, company_count as companies, job_rank, company_rank"


def _rows(con, sql: str, params: list | None = None) -> list[dict]:
    cur = con.execute(sql, params or [])
    names = [d[0] for d in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def collect(con) -> dict:
    ranked = """(select *, rank() over (order by job_count desc) as job_rank,
                 rank() over (order by company_count desc) as company_rank from dim_skill)"""
    totals = _rows(con, """
        select (select count(*) from fct_job_posting) as postings,
               count(*) as jobs,
               count(distinct company_key) as companies,
               count(*) filter (source_count > 1) as jobs_in_two_sources,
               strftime(max(last_collected_at at time zone 'UTC'), '%Y-%m-%d') as collected_on
        from fct_job""")[0]
    if not totals["jobs"]:
        raise SystemExit("no jobs in the warehouse: nothing to publish")
    totals |= _rows(con, """
        select count(*) filter (status = 'ok') as extracted, count(*) filter (status <> 'ok') as not_extracted
        from fct_job_requirement""")[0]
    totals["job_skill_pairs"] = con.execute("select count(*) from brg_job_skill").fetchone()[0]
    totals["largest_company_share"] = con.execute(
        "select max(n) / sum(n) from (select count(*) as n from fct_job group by company_key)").fetchone()[0]
    totals["board_companies"] = con.execute(
        "select count(distinct company_key) from fct_job_posting where source in ('ashby', 'lever')").fetchone()[0]
    few_below = FEW_COMPANIES_SHARE * totals["companies"]
    by_jobs = _rows(con, f"select {_SKILL} from {ranked} order by jobs desc, companies desc, name limit {TOP}")
    # the first skill of the jobs ranking that few companies ask for
    example = next((r for r in by_jobs if r["companies"] < few_below), None)
    if example:
        example = {**example, "jobs_of_one_company": con.execute("""
            select max(n) from (
                select count(*) as n
                from fct_job j join brg_job_skill b using (job_key) join dim_skill d using (skill_key)
                where d.display_name = ? and d.category = ? group by j.company_key)""",
            [example["name"], example["category"]]).fetchone()[0]}
    return {
        "totals": totals,
        "few_companies_below": few_below,
        "example": example,
        "by_jobs": by_jobs,
        "by_companies": _rows(con, f"select {_SKILL} from {ranked} order by companies desc, jobs desc, name limit {TOP}"),
        "by_category": {
            c: _rows(con, f"""select {_SKILL} from {ranked} where category = ?
                              order by companies desc, jobs desc, name limit {PER_CATEGORY}""", [c])
            for c in CATEGORIES
        },
        "data_engineer": {
            **_rows(con, """select count(*) as jobs, count(distinct company_key) as companies
                            from fct_job where regexp_matches(lower(title), ?)""", [DATA_ENGINEER])[0],
            "skills": _rows(con, """
                select d.display_name as name, count(distinct j.company_key) as companies, count(*) as jobs
                from fct_job j join brg_job_skill b using (job_key) join dim_skill d using (skill_key)
                where regexp_matches(lower(j.title), ?)
                group by d.skill_key, d.display_name order by companies desc, jobs desc, name limit 12""", [DATA_ENGINEER]),
        },
    }


THEMES = {
    "light": {"bg": "#ffffff", "ink": "#191919", "soft": "#666666", "line": "#e3e3e3", "main": "#257de0", "few": "#f47230"},
    "dark": {"bg": "#191919", "ink": "#efefef", "soft": "#9c9c9c", "line": "#383838", "main": "#338ced", "few": "#e76624"},
}


def rank_svg(data: dict, theme: str) -> str:
    """The two rankings side by side, as a static image for the README."""
    t = THEMES[theme]
    row, top, bar_max = 30, 104, 190
    height = top + row * TOP + 46
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 {height}" width="900" height="{height}" role="img" '
        f'aria-label="The ten most requested skills, counted by jobs and by companies" '
        f'font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
        f'<rect width="900" height="{height}" rx="8" fill="{t["bg"]}"/>',
    ]
    for x, title, rows, field in ((28, "Counting jobs", data["by_jobs"], "jobs"),
                                  (478, "Counting companies", data["by_companies"], "companies")):
        out.append(f'<text x="{x}" y="44" font-size="20" font-weight="600" fill="{t["ink"]}">{title}</text>')
        out.append(f'<text x="{x}" y="68" font-size="13" fill="{t["soft"]}">Number of {field} that ask for the skill</text>')
        out.append(f'<line x1="{x + 156}" x2="{x + 156}" y1="{top - 14}" y2="{top + row * len(rows) - 8}" stroke="{t["line"]}"/>')
        biggest = rows[0][field] if rows else 1
        for i, r in enumerate(rows):
            y = top + i * row
            width = max(bar_max * r[field] / biggest, 4)
            color = t["few"] if r["companies"] < data["few_companies_below"] else t["main"]
            out.append(f'<text x="{x + 146}" y="{y + 5}" text-anchor="end" font-size="14" fill="{t["ink"]}">{escape(r["name"])}</text>')
            out.append(f'<path d="M{x + 156} {y - 8}h{width - 4:.1f}a4 4 0 0 1 4 4v8a4 4 0 0 1 -4 4h-{width - 4:.1f}z" fill="{color}"/>')
            out.append(f'<text x="{x + 164 + width:.1f}" y="{y + 5}" font-size="13" fill="{t["soft"]}">{r[field]:,}</text>')
    y = height - 22
    out.append(f'<rect x="28" y="{y - 10}" width="12" height="12" rx="3" fill="{t["few"]}"/>')
    out.append(f'<text x="48" y="{y}" font-size="13" fill="{t["soft"]}">Asked for by fewer than 1% of the companies</text>')
    out.append(f'<rect x="338" y="{y - 10}" width="12" height="12" rx="3" fill="{t["main"]}"/>')
    out.append(f'<text x="358" y="{y}" font-size="13" fill="{t["soft"]}">1% or more</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def render(data: dict, lang: str) -> str:
    # "</" would close the script element that carries the data
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = TEMPLATE.read_text(encoding="utf-8")
    for mark in ("__DATA__", "__LANG__"):
        if mark not in page:
            raise SystemExit(f"{TEMPLATE.name} has no {mark}")
    return page.replace("__LANG__", lang).replace("__DATA__", payload)


def write(db_path: str, out_dir: str) -> dict:
    con = duckdb.connect(db_path, read_only=True)
    try:
        data = collect(con)
    finally:
        con.close()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "results.json": json.dumps(data, ensure_ascii=False, indent=1) + "\n",
        "index.html": render(data, "en"),
        "pt.html": render(data, "pt-BR"),
        "rank-light.svg": rank_svg(data, "light"),
        "rank-dark.svg": rank_svg(data, "dark"),
    }
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8", newline="\n")
    return data["totals"]


if __name__ == "__main__":
    print(write(sys.argv[1], sys.argv[2]))

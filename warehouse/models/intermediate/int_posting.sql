{#
  One row per posting (source + source_id). The same job in two sources still
  shows up twice here; deduplication is the next step.
  Company: Ashby/Lever through the company_board seed; Himalayas through companySlug.
#}
{% set columns %}
    source, source_id, board, title, department, team, location_text, country_text,
    workplace, workplace_origin, employment_type, source_seniority,
    salary_component_count, salary_min, salary_max, currency, salary_period,
    published_at, url, description_text, first_collected_at, last_collected_at, collection_count
{% endset %}

with ats as (
    select {{ columns }} from {{ ref('stg_ashby__job') }}
    union all
    select {{ columns }} from {{ ref('stg_lever__job') }}
),
ats_company as (
    select
        a.*,
        c.company_slug,
        c.company_name,
        cast(null as timestamptz) as expires_at
    from ats a
    left join {{ ref('company_board') }} c
        on c.source = a.source and c.board = a.board
),
himalayas as (
    select
        {{ columns }},
        board as company_slug,
        source_company_name as company_name,
        expires_at
    from {{ ref('stg_himalayas__job') }}
)
select
    md5(source || '|' || source_id) as posting_key,
    *
from (
    select * from ats_company
    union all by name
    select * from himalayas
)

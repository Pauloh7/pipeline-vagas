{#
  One row per skill (normalized spelling + synonyms from the skill_alias seed).
  'recurring' = shows up in at least 3 jobs from at least 2 companies. Measured on
  16/12/2026 against the test gold set (Haiku 5.5): filtering by it raises precision
  from 0.82 to 0.86 and drops coverage from 0.83 to 0.62. That is why it is a column,
  not a filter. To measure demand use company_count: job_count is inflated by tsmg
  (2.7k jobs with the same text; "Gmail" in 1,450 jobs from 10 companies).
#}
with usage as (
    select
        b.skill_key,
        b.text_key,
        b.original_name,
        b.canonical_name,
        b.category,
        b.required,
        j.company_key,
        b.job_key
    from {{ ref('brg_job_skill') }} b
    join {{ ref('fct_job') }} j using (job_key)
)
select
    skill_key,
    text_key as normalized_name,
    coalesce(max(canonical_name), mode(original_name)) as display_name,
    count(distinct original_name) as spelling_count,
    mode(category) as category,
    count(distinct job_key) as job_count,
    count(distinct company_key) as company_count,
    avg(case when required then 1.0 else 0.0 end) as required_share,
    count(distinct job_key) >= 3 and count(distinct company_key) >= 2 as recurring
from usage
group by skill_key, text_key

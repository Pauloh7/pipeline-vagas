{#
  Grain: one job (fct_job). A job not yet extracted gets status 'pending'
  instead of disappearing or looking like a job with no requirements.
#}
select
    j.job_key,
    coalesce(e.status, 'pending') as status,
    e.detail,
    e.seniority,
    e.min_years_experience,
    e.education,
    coalesce(len(e.skills), 0) as skill_count,
    coalesce(len(e.rejected_skills), 0) as rejected_skill_count,
    e.model,
    e.prompt_version,
    e.extracted_at,
    e.meta.seconds as llm_seconds
from {{ ref('fct_job') }} j
left join {{ ref('stg_extraction__requirement') }} e using (job_key)

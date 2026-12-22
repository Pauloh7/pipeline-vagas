{#
  Grain: one job posting in one source. Salary stays in its original period;
  converting hour/month to year would mean assuming working hours.
#}
select
    p.posting_key,
    md5(p.company_slug) as company_key,
    p.source,
    p.source_id,
    p.title,
    p.department,
    p.team,
    p.location_text,
    p.country_text,
    p.workplace,
    p.workplace_origin,
    p.employment_type,
    p.source_seniority,
    p.salary_min,
    p.salary_max,
    p.currency,
    p.salary_period,
    p.published_at,
    p.expires_at,
    p.url,
    length(p.description_text) as description_length,
    p.first_collected_at,
    p.last_collected_at,
    p.collection_count
from {{ ref('int_posting') }} p

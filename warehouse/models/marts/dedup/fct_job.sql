with postings as (
    select b.job_key, p.*
    from {{ ref('brg_posting_job') }} b
    join {{ ref('fct_job_posting') }} p using (posting_key)
),
-- Representative: an ATS posting before Himalayas, then the smallest posting_key.
-- Does not rely on job_key being the key of a posting in the group (the key is
-- stable across runs and may belong to a posting that left the group).
representative as (
    select *
    from postings
    qualify row_number() over (partition by job_key order by (source = 'himalayas'), posting_key) = 1
),
summary as (
    select
        job_key,
        count(*) as posting_count,
        count(distinct source) as source_count,
        list(distinct source order by source) as sources,
        list(distinct location_text order by location_text) filter (where location_text is not null) as locations,
        min(published_at) as first_published_at,
        min(first_collected_at) as first_collected_at,
        max(last_collected_at) as last_collected_at
    from postings
    group by job_key
)
select
    s.job_key,
    rep.company_key,
    rep.title,
    rep.department,
    rep.country_text,
    rep.workplace,
    rep.workplace_origin,
    rep.employment_type,
    rep.salary_min,
    rep.salary_max,
    rep.currency,
    rep.salary_period,
    rep.posting_key as representative_key,
    rep.source as representative_source,
    rep.url as representative_url,
    s.posting_count,
    s.source_count,
    s.sources,
    s.locations,
    s.first_published_at,
    s.first_collected_at,
    s.last_collected_at
from summary s
join representative rep using (job_key)

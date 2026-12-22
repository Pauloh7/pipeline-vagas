{{ config(tags = ['dedup']) }}
-- Every posting has a job. Catches deduplication run before the latest
-- collection (a new posting that has not been grouped yet).
select p.posting_key, p.source, p.title
from {{ ref('fct_job_posting') }} p
left join {{ ref('brg_posting_job') }} b using (posting_key)
where b.posting_key is null

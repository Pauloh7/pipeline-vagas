select
    g.posting_key,
    g.job_key,
    p.source,
    d.decision as himalayas_decision,
    d.candidate_group_count,
    g.run_at as deduplicated_at
from {{ source('dedup', 'posting_group') }} g
join {{ ref('fct_job_posting') }} p using (posting_key)
left join {{ source('dedup', 'himalayas_decision') }} d on d.himalayas_key = g.posting_key

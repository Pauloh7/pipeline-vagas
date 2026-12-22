{#
  Grain: one collection run x board (on Himalayas, the pages added up).
  Run status: error if any page or board failed.
#}
select
    source,
    board,
    run_id,
    min(collected_at) as collected_at,
    case
        when bool_or(status = 'error') then 'error'
        when bool_and(status = 'company_not_found') then 'company_not_found'
        when bool_or(status not in ('ok', 'empty')) then 'unknown'
        when sum(job_count) = 0 then 'empty'
        else 'ok'
    end as status,
    sum(job_count) as job_count,
    count(*) as status_record_count,
    string_agg(detail, ' | ') filter (where status = 'error') as error_detail
from {{ ref('stg_collect__status') }}
group by source, board, run_id

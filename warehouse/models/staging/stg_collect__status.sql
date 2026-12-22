select
    source,
    board,
    run_id,
    status,
    job_count,
    detail,
    collected_at
from {{ read_raw_status() }}

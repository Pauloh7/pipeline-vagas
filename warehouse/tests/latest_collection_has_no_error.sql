{{ config(severity = 'warn') }}
-- Warns when the latest run of a board ended in error.
select source, board, run_id, error_detail
from {{ ref('fct_collection_board') }}
qualify row_number() over (partition by source, board order by collected_at desc) = 1
    and status = 'error'

{#
  Reads the raw-layer JSONL written by the collection (collect/pipelines.py).
  A source with no file makes read_json fail on purpose: a collection that
  did not run must not turn into an empty table.
#}
{% macro read_raw_jobs(source) %}
read_json(
    '{{ var("raw_dir") }}/{{ source }}/*/*_jobs.jsonl',
    format = 'newline_delimited',
    columns = {
        source: 'VARCHAR', board: 'VARCHAR', source_id: 'VARCHAR',
        collected_at: 'TIMESTAMPTZ', run_id: 'VARCHAR', payload: 'JSON'
    }
)
{% endmacro %}

{% macro read_raw_status() %}
read_json(
    '{{ var("raw_dir") }}/*/*/*_status.jsonl',
    format = 'newline_delimited',
    columns = {
        source: 'VARCHAR', board: 'VARCHAR', status: 'VARCHAR', job_count: 'INTEGER',
        detail: 'VARCHAR', collected_at: 'TIMESTAMPTZ', run_id: 'VARCHAR'
    }
)
{% endmacro %}

{#
  One row per posting (the latest collection) with the history of when it was seen.
  key: columns that identify the posting in the source. On Himalayas the guid
  is already unique, and the same job arrives through the feed and through the
  search by company.
#}
{% macro latest_with_history(source, key='board, source_id') %}
with raw as (
    select * from {{ read_raw_jobs(source) }}
),
history as (
    select
        {{ key }},
        min(collected_at) as first_collected_at,
        max(collected_at) as last_collected_at,
        count(distinct run_id) as collection_count
    from raw
    group by {{ key }}
),
latest as (
    select *
    from raw
    qualify row_number() over (partition by {{ key }} order by collected_at desc, run_id desc) = 1
)
select
    l.board,
    l.source_id,
    l.payload,
    l.run_id,
    h.first_collected_at,
    h.last_collected_at,
    h.collection_count
from latest l
join history h using ({{ key }})
{% endmacro %}

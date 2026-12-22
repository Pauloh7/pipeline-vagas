{{ config(tags = ['extraction']) }}
{#
  Reads data/extraction/*.jsonl (python -m extraction.run). A job can have
  several lines (the text changed, another model or prompt version): the
  latest one wins. Read only while extraction is stopped: the last line of a
  file being written may be incomplete, and then read_json fails.
#}
with raw as (
    select *
    from read_json(
        '{{ var("extraction_dir") }}/*.jsonl',
        format = 'newline_delimited',
        columns = {
            job_key: 'VARCHAR', text_hash: 'VARCHAR', model: 'VARCHAR', prompt_version: 'VARCHAR',
            seniority: 'VARCHAR', extracted_at: 'TIMESTAMPTZ', status: 'VARCHAR', detail: 'VARCHAR',
            skills: 'STRUCT(skill VARCHAR, category VARCHAR, required BOOLEAN, evidence VARCHAR)[]',
            rejected_skills: 'STRUCT(skill VARCHAR, category VARCHAR, required BOOLEAN, evidence VARCHAR, reason VARCHAR)[]',
            model_seniority: 'VARCHAR', min_years_experience: 'INTEGER', rejected_years_experience: 'INTEGER',
            education: 'VARCHAR',
            meta: 'STRUCT(model VARCHAR, prompt_version VARCHAR, input_tokens INTEGER, output_tokens INTEGER, seconds DOUBLE, done_reason VARCHAR)'
        }
    )
)
select *
from raw
qualify row_number() over (partition by job_key order by extracted_at desc, prompt_version desc) = 1

-- Fails a posting whose extracted description has less than 80% of the raw text
-- (all description fields, without tags). Catches an ignored text field, like
-- Lever with an empty descriptionPlain and the HTML filled in.
with raw as (
    select 'lever' as source, source_id, collected_at,
        coalesce(payload ->> 'description', '') || ' ' || coalesce(payload ->> 'additional', '') || ' ' ||
        coalesce(list_aggregate(list_transform(
            from_json(coalesce(payload -> 'lists', '[]'), '[{"text":"VARCHAR","content":"VARCHAR"}]'),
            lambda l: coalesce(l.text, '') || ' ' || coalesce(l.content, '')), 'string_agg', ' '), '') as html
    from {{ read_raw_jobs('lever') }}
    union all
    select 'ashby', source_id, collected_at, coalesce(payload ->> 'descriptionHtml', '') from {{ read_raw_jobs('ashby') }}
    union all
    select 'himalayas', source_id, collected_at, coalesce(payload ->> 'description', '') from {{ read_raw_jobs('himalayas') }}
),
latest as (
    select source, source_id, length({{ html_to_text('html') }}) as raw_length
    from raw
    qualify row_number() over (partition by source, source_id order by collected_at desc) = 1
)
select p.source, p.source_id, l.raw_length, length(p.description_text) as extracted_length
from {{ ref('int_posting') }} p
join latest l on l.source = p.source and l.source_id = p.source_id
where l.raw_length > 0
  and coalesce(length(p.description_text), 0) < 0.8 * l.raw_length

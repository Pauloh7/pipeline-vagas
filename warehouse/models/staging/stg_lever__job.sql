{#
  Lever's public API has no publication date: createdAt is when the job was
  created in Lever. It goes into published_at with that caveat (see schema.yml).
#}
with base as (
    {{ latest_with_history('lever') }}
),
fields as (
    select
        *,
        payload ->> 'workplaceType' as raw_workplace_type,
        -- lowercase, '-' becomes a space and repeated spaces become one: 'Full-Time' = 'Full time'
        regexp_replace(lower(replace(payload -> 'categories' ->> 'commitment', '-', ' ')), '\s+', ' ', 'g') as commitment,
        payload -> 'categories' ->> 'commitment' as raw_commitment,
        payload -> 'salaryRange' as salary_range,
        from_json(coalesce(payload -> 'lists', '[]'), '[{"text":"VARCHAR","content":"VARCHAR"}]') as lists
    from base
)
select
    'lever' as source,
    source_id,
    board,
    payload ->> 'text' as title,
    payload -> 'categories' ->> 'department' as department,
    payload -> 'categories' ->> 'team' as team,
    payload -> 'categories' ->> 'location' as location_text,
    payload ->> 'country' as country_text,
    case
        when raw_workplace_type is null or raw_workplace_type = 'unspecified' then 'not_stated'
        when raw_workplace_type = 'remote' then 'remote'
        when raw_workplace_type = 'hybrid' then 'hybrid'
        when raw_workplace_type = 'onsite' then 'onsite'
        else 'unknown:' || raw_workplace_type
    end as workplace,
    'source_field' as workplace_origin,
    case
        when commitment is null then 'not_stated'
        when commitment in ('full time', 'on the road full time') then 'full_time'
        when commitment in ('part time', 'on the road part time') then 'part_time'
        when commitment in ('full time/part time', 'full time or part time') then 'full_or_part_time'
        when commitment in ('internship', 'internship/co op') then 'internship'
        when commitment in ('contract', 'contractor', 'contract full time', 'contract part time') then 'contract'
        when commitment in ('temporary', 'seasonal', 'fixed term') then 'temporary'
        -- 'Homeoffice' (CI&T) describes the workplace, not the employment type
        when commitment = 'homeoffice' then 'not_stated'
        else 'unknown:' || raw_commitment
    end as employment_type,
    cast(null as varchar[]) as source_seniority,
    case when salary_range is null then 0 else 1 end as salary_component_count,
    cast(salary_range ->> 'min' as double) as salary_min,
    cast(salary_range ->> 'max' as double) as salary_max,
    salary_range ->> 'currency' as currency,
    case
        when salary_range is null then null
        when salary_range ->> 'interval' = 'per-year-salary' then 'year'
        when salary_range ->> 'interval' = 'per-month-salary' then 'month'
        when salary_range ->> 'interval' = 'bi-week-salary' then 'biweek'
        when salary_range ->> 'interval' = 'per-week-salary' then 'week'
        when salary_range ->> 'interval' = 'per-day-wage' then 'day'
        when salary_range ->> 'interval' = 'per-hour-wage' then 'hour'
        else 'unknown:' || (salary_range ->> 'interval')
    end as salary_period,
    to_timestamp(cast(payload ->> 'createdAt' as bigint) / 1000.0) as published_at,
    payload ->> 'hostedUrl' as url,
    nullif(trim(concat_ws(
        chr(10) || chr(10),
        -- always from the HTML: descriptionPlain sometimes holds only the opening
        -- (e.g. CI&T) or is empty (tsmg, zoox), with the body only in the HTML
        nullif({{ html_to_text("payload ->> 'description'") }}, ''),
        nullif(trim(list_aggregate(
            list_transform(lists, lambda l: trim(coalesce(l.text, '') || chr(10) || {{ html_to_text('l.content') }})),
            'string_agg', chr(10) || chr(10)
        )), ''),
        nullif({{ html_to_text("payload ->> 'additional'") }}, '')
    )), '') as description_text,
    first_collected_at,
    last_collected_at,
    collection_count
from fields

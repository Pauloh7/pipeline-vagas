{#
  Himalayas has no workplace field. Its documentation (himalayas.app/api,
  read on 16/12/2026) describes the API as a feed of "remote jobs", without
  promising it job by job; hence workplace_origin = 'source_docs'.
  salaryPeriod is filled in even without a salary: it only counts with min or max.
#}
with base as (
    {{ latest_with_history('himalayas', key='source_id') }}
),
fields as (
    select
        *,
        payload ->> 'employmentType' as raw_employment_type,
        payload ->> 'salaryPeriod' as raw_salary_period,
        cast(payload ->> 'minSalary' as double) as min_salary,
        cast(payload ->> 'maxSalary' as double) as max_salary,
        from_json(coalesce(payload -> 'locationRestrictions', '[]'), '["VARCHAR"]') as locations,
        from_json(coalesce(payload -> 'seniority', '[]'), '["VARCHAR"]') as seniority
    from base
)
select
    'himalayas' as source,
    source_id,
    payload ->> 'companySlug' as board,
    payload ->> 'title' as title,
    cast(null as varchar) as department,
    cast(null as varchar) as team,
    array_to_string(locations, '; ') as location_text,
    case when len(locations) = 1 then locations[1] end as country_text,
    'remote' as workplace,
    'source_docs' as workplace_origin,
    case
        when raw_employment_type is null then 'not_stated'
        when raw_employment_type = 'Full Time' then 'full_time'
        when raw_employment_type = 'Part Time' then 'part_time'
        when raw_employment_type = 'Intern' then 'internship'
        when raw_employment_type = 'Contractor' then 'contract'
        when raw_employment_type = 'Temporary' then 'temporary'
        when raw_employment_type = 'Volunteer' then 'volunteer'
        when raw_employment_type = 'Other' then 'other'
        else 'unknown:' || raw_employment_type
    end as employment_type,
    seniority as source_seniority,
    case when min_salary is null and max_salary is null then 0 else 1 end as salary_component_count,
    min_salary as salary_min,
    max_salary as salary_max,
    case when min_salary is null and max_salary is null then null else payload ->> 'currency' end as currency,
    case
        when min_salary is null and max_salary is null then null
        when raw_salary_period = 'annual' then 'year'
        when raw_salary_period = 'monthly' then 'month'
        when raw_salary_period = 'weekly' then 'week'
        when raw_salary_period = 'daily' then 'day'
        when raw_salary_period = 'hourly' then 'hour'
        else 'unknown:' || coalesce(raw_salary_period, 'null')
    end as salary_period,
    to_timestamp(cast(payload ->> 'pubDate' as bigint)) as published_at,
    payload ->> 'guid' as url,
    nullif({{ html_to_text("payload ->> 'description'") }}, '') as description_text,
    payload ->> 'companyName' as source_company_name,
    to_timestamp(cast(payload ->> 'expiryDate' as bigint)) as expires_at,
    first_collected_at,
    last_collected_at,
    collection_count
from fields

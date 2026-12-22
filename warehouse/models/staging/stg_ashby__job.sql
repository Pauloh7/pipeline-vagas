with base as (
    {{ latest_with_history('ashby') }}
),
fields as (
    select
        *,
        payload ->> 'workplaceType' as raw_workplace_type,
        payload ->> 'employmentType' as raw_employment_type,
        list_filter(
            from_json(
                coalesce(payload -> 'compensation' -> 'summaryComponents', '[]'),
                '[{"compensationType":"VARCHAR","interval":"VARCHAR","currencyCode":"VARCHAR","minValue":"DOUBLE","maxValue":"DOUBLE"}]'
            ),
            lambda c: c.compensationType = 'Salary'
        ) as salary_components
    from base
)
select
    'ashby' as source,
    source_id,
    board,
    payload ->> 'title' as title,
    payload ->> 'department' as department,
    payload ->> 'team' as team,
    payload ->> 'location' as location_text,
    payload -> 'address' -> 'postalAddress' ->> 'addressCountry' as country_text,
    case
        when raw_workplace_type is null then 'not_stated'
        when raw_workplace_type = 'Remote' then 'remote'
        when raw_workplace_type = 'Hybrid' then 'hybrid'
        when raw_workplace_type = 'OnSite' then 'onsite'
        else 'unknown:' || raw_workplace_type
    end as workplace,
    'source_field' as workplace_origin,
    case
        when raw_employment_type is null then 'not_stated'
        when raw_employment_type = 'FullTime' then 'full_time'
        when raw_employment_type = 'PartTime' then 'part_time'
        when raw_employment_type = 'Intern' then 'internship'
        when raw_employment_type = 'Contract' then 'contract'
        when raw_employment_type = 'Temporary' then 'temporary'
        else 'unknown:' || raw_employment_type
    end as employment_type,
    cast(null as varchar[]) as source_seniority,
    len(salary_components) as salary_component_count,
    salary_components[1].minValue as salary_min,
    salary_components[1].maxValue as salary_max,
    salary_components[1].currencyCode as currency,
    case
        when len(salary_components) = 0 then null
        when salary_components[1].interval = '1 YEAR' then 'year'
        when salary_components[1].interval = '1 MONTH' then 'month'
        when salary_components[1].interval = '1 WEEK' then 'week'
        when salary_components[1].interval = '1 DAY' then 'day'
        when salary_components[1].interval = '1 HOUR' then 'hour'
        else 'unknown:' || salary_components[1].interval
    end as salary_period,
    cast(payload ->> 'publishedAt' as timestamptz) as published_at,
    payload ->> 'jobUrl' as url,
    payload ->> 'descriptionPlain' as description_text,
    first_collected_at,
    last_collected_at,
    collection_count
from fields

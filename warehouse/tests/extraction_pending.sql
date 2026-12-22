{{ config(tags = ['extraction'], severity = 'warn') }}
-- Warns how many jobs have no extraction yet or ended in error.
select status, count(*) as job_count
from {{ ref('fct_job_requirement') }}
where status in ('pending', 'error')
group by status

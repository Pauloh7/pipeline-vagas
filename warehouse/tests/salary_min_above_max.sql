-- Fails a posting with a minimum salary above the maximum, or a period without a value.
select posting_key, source, source_id, salary_min, salary_max, salary_period
from {{ ref('int_posting') }}
where (salary_min > salary_max)
   or (salary_period is not null and salary_min is null and salary_max is null)
   or (salary_period is null and (salary_min is not null or salary_max is not null))

{{ config(tags = ['dedup']) }}
-- Fails a job with postings from different companies (blocking is by company).
select b.job_key, count(distinct p.company_key) as company_count
from {{ ref('brg_posting_job') }} b
join {{ ref('fct_job_posting') }} p using (posting_key)
group by b.job_key
having count(distinct p.company_key) > 1

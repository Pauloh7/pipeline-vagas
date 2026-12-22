{#
  Company by slug. The same slug in different sources is the same company only
  when the company_board seed says so for Ashby/Lever; on Himalayas the slug is
  its own. Matching companies with different slugs is left to deduplication
  (step 3).
#}
select
    md5(company_slug) as company_key,
    company_slug,
    max(company_name) as company_name,
    list(distinct source order by source) as sources,
    count(*) as posting_count
from {{ ref('int_posting') }}
group by company_slug

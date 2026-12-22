-- Every collected Ashby/Lever board must be in the company_board seed.
select distinct source, board
from {{ ref('int_posting') }}
where source in ('ashby', 'lever') and company_slug is null

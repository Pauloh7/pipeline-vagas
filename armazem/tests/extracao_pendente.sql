{{ config(tags = ['extracao'], severity = 'warn') }}
-- Avisa quantas vagas ainda não têm extração ou deram erro.
select situacao, count(*) as qtd
from {{ ref('fct_requisito_vaga') }}
where situacao in ('pendente', 'erro')
group by situacao

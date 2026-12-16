{{ config(tags = ['dedup']) }}
-- Reprova vaga com anúncios de empresas diferentes (o bloqueio é por empresa).
select b.chave_grupo, count(distinct a.chave_empresa) as qtd_empresas
from {{ ref('brg_anuncio_vaga') }} b
join {{ ref('fct_anuncio_vaga') }} a using (chave_vaga)
group by b.chave_grupo
having count(distinct a.chave_empresa) > 1

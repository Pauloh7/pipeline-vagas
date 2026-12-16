{{ config(tags = ['dedup']) }}
-- Todo anúncio tem vaga. Pega deduplicação rodada antes da última coleta
-- (anúncio novo que ainda não foi agrupado).
select a.chave_vaga, a.fonte, a.titulo
from {{ ref('fct_anuncio_vaga') }} a
left join {{ ref('brg_anuncio_vaga') }} b using (chave_vaga)
where b.chave_vaga is null

select
    g.chave_vaga,
    g.chave_grupo,
    a.fonte,
    d.decisao as decisao_himalayas,
    d.qtd_grupos_candidatos,
    g.executado_em as deduplicado_em
from {{ source('dedup', 'grupo_anuncio') }} g
join {{ ref('fct_anuncio_vaga') }} a using (chave_vaga)
left join {{ source('dedup', 'decisao_himalayas') }} d on d.chave_h = g.chave_vaga

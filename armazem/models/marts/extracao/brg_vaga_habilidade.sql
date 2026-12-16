{#
  Grão: vaga x habilidade aceita (com evidência no texto). Nome normalizado:
  minúsculas, espaços e pontuação das pontas removidos ("JavaScript" = "javascript").
#}
with itens as (
    select e.chave_grupo, unnest(e.habilidades) as h
    from {{ ref('stg_extracao__requisito') }} e
    join {{ ref('fct_vaga') }} v using (chave_grupo)
    where e.situacao = 'ok'
),
normalizados as (
    select
        chave_grupo,
        h.habilidade as nome_original,
        trim(regexp_replace(lower(h.habilidade), '\s+', ' ', 'g'), ' .,:;-') as nome_normalizado,
        h.categoria,
        h.obrigatoria,
        h.trecho
    from itens
)
select
    chave_grupo,
    md5(nome_normalizado) as chave_habilidade,
    nome_original,
    nome_normalizado,
    categoria,
    obrigatoria,
    trecho
from normalizados
where nome_normalizado <> ''
qualify row_number() over (partition by chave_grupo, nome_normalizado order by obrigatoria desc, nome_original) = 1

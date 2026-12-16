{#
  Grão: vaga x habilidade aceita (com evidência no texto).
  grafia: minúsculas, sem acento e sem pontuação (mantém letras de qualquer
  alfabeto, dígitos, + e #): "Node.js" = "nodejs", "inglés" = "inglês".
  Sinônimos vêm do seed habilidade_alias ("MS Excel" -> Excel, "Deutsch" -> German),
  conferidos nos dados em 16/12/2026.
#}
with itens as (
    select e.chave_grupo, unnest(e.habilidades) as h
    from {{ ref('stg_extracao__requisito') }} e
    join {{ ref('fct_vaga') }} v using (chave_grupo)
    where e.situacao = 'ok'
),
com_grafia as (
    select
        chave_grupo,
        h.habilidade as nome_original,
        regexp_replace(strip_accents(lower(h.habilidade)), '[^\p{L}\p{N}+#]', '', 'g') as grafia,
        h.categoria,
        h.obrigatoria,
        h.trecho
    from itens
),
canonico as (
    select
        g.*,
        a.canonico as nome_canonico,
        coalesce(
            regexp_replace(strip_accents(lower(a.canonico)), '[^\p{L}\p{N}+#]', '', 'g'),
            g.grafia
        ) as chave_texto
    from com_grafia g
    left join {{ ref('habilidade_alias') }} a on a.grafia = g.grafia
)
select
    chave_grupo,
    md5(chave_texto) as chave_habilidade,
    chave_texto,
    nome_original,
    nome_canonico,
    categoria,
    obrigatoria,
    trecho
from canonico
where chave_texto <> ''
qualify row_number() over (partition by chave_grupo, chave_texto order by obrigatoria desc, nome_original) = 1

{#
  Uma linha por habilidade normalizada. 'recorrente' = aparece em pelo menos
  3 vagas de pelo menos 2 empresas; o resto tende a ser ruído do modelo
  ("technical fluency", "value articulation"). Isso ainda não foi medido
  contra o gabarito.
#}
with uso as (
    select
        b.chave_habilidade,
        b.nome_normalizado,
        b.nome_original,
        b.categoria,
        b.obrigatoria,
        v.chave_empresa,
        b.chave_grupo
    from {{ ref('brg_vaga_habilidade') }} b
    join {{ ref('fct_vaga') }} v using (chave_grupo)
)
select
    chave_habilidade,
    nome_normalizado,
    mode(nome_original) as nome_exibicao,
    mode(categoria) as categoria,
    count(distinct chave_grupo) as qtd_vagas,
    count(distinct chave_empresa) as qtd_empresas,
    avg(case when obrigatoria then 1.0 else 0.0 end) as fracao_obrigatoria,
    count(distinct chave_grupo) >= 3 and count(distinct chave_empresa) >= 2 as recorrente
from uso
group by chave_habilidade, nome_normalizado

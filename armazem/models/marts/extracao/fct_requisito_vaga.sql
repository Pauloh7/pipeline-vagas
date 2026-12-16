{#
  Grão: uma vaga (fct_vaga). Vaga ainda não extraída fica com situacao
  'pendente', em vez de sumir ou parecer vaga sem requisitos.
#}
select
    v.chave_grupo,
    coalesce(e.situacao, 'pendente') as situacao,
    e.detalhe,
    e.senioridade,
    e.anos_experiencia_min,
    e.formacao,
    coalesce(len(e.habilidades), 0) as qtd_habilidades,
    coalesce(len(e.habilidades_rejeitadas), 0) as qtd_habilidades_rejeitadas,
    e.modelo,
    e.versao_prompt,
    e.extraido_em,
    e.meta.segundos as segundos_llm
from {{ ref('fct_vaga') }} v
left join {{ ref('stg_extracao__requisito') }} e using (chave_grupo)

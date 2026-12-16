{#
  Uma linha por anúncio (fonte + id_fonte). A mesma vaga em duas fontes
  ainda aparece duas vezes aqui; a deduplicação é a próxima etapa.
  Empresa: Ashby/Lever pelo seed empresa_board; Himalayas pelo companySlug.
#}
{% set colunas %}
    fonte, id_fonte, board, titulo, departamento, time, local_texto, pais_texto,
    modalidade, modalidade_origem, tipo_emprego, senioridade_fonte,
    qtd_componentes_salario, salario_min, salario_max, moeda, periodo_salario,
    publicado_em, url, descricao_texto, primeira_coleta_em, ultima_coleta_em, qtd_coletas
{% endset %}

with ats as (
    select {{ colunas }} from {{ ref('stg_ashby__vaga') }}
    union all
    select {{ colunas }} from {{ ref('stg_lever__vaga') }}
),
ats_empresa as (
    select
        a.*,
        e.empresa_slug,
        e.empresa_nome,
        cast(null as timestamptz) as expira_em
    from ats a
    left join {{ ref('empresa_board') }} e
        on e.fonte = a.fonte and e.board = a.board
),
himalayas as (
    select
        {{ colunas }},
        board as empresa_slug,
        empresa_nome_fonte as empresa_nome,
        expira_em
    from {{ ref('stg_himalayas__vaga') }}
)
select
    md5(fonte || '|' || id_fonte) as chave_vaga,
    *
from (
    select * from ats_empresa
    union all by name
    select * from himalayas
)

{#
  Grão: um anúncio de vaga numa fonte. Salário fica no período original;
  converter hora/mês para ano exigiria supor carga horária.
#}
select
    v.chave_vaga,
    md5(v.empresa_slug) as chave_empresa,
    v.fonte,
    v.id_fonte,
    v.titulo,
    v.departamento,
    v.time,
    v.local_texto,
    v.pais_texto,
    v.modalidade,
    v.modalidade_origem,
    v.tipo_emprego,
    v.senioridade_fonte,
    v.salario_min,
    v.salario_max,
    v.moeda,
    v.periodo_salario,
    v.publicado_em,
    v.expira_em,
    v.url,
    length(v.descricao_texto) as tamanho_descricao,
    v.primeira_coleta_em,
    v.ultima_coleta_em,
    v.qtd_coletas
from {{ ref('int_vaga_unificada') }} v

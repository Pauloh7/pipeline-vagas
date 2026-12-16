{#
  Grão: uma execução da coleta x board (no Himalayas, as páginas somadas).
  Situação da execução: erro se qualquer página/board falhou.
#}
select
    fonte,
    board,
    execucao,
    min(coletado_em) as coletado_em,
    case
        when bool_or(situacao = 'erro') then 'erro'
        when sum(qtd_vagas) = 0 then 'vazio'
        else 'ok'
    end as situacao,
    sum(qtd_vagas) as qtd_vagas,
    count(*) as qtd_registros_status,
    string_agg(detalhe, ' | ') filter (where situacao = 'erro') as detalhe_erro
from {{ ref('stg_coleta__status') }}
group by fonte, board, execucao

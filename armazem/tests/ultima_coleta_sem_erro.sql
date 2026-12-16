{{ config(severity = 'warn') }}
-- Avisa quando a execução mais recente de um board terminou em erro.
select fonte, board, execucao, detalhe_erro
from {{ ref('fct_coleta_board') }}
qualify row_number() over (partition by fonte, board order by coletado_em desc) = 1
    and situacao = 'erro'

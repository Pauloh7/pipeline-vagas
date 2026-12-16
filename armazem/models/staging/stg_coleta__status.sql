select
    fonte,
    board,
    execucao,
    situacao,
    qtd_vagas,
    detalhe,
    coletado_em
from {{ ler_raw_status() }}

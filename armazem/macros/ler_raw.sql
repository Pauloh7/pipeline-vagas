{#
  Lê os JSONL da camada raw gravados pela coleta (coleta/pipelines.py).
  Fonte sem arquivo faz o read_json falhar: é o comportamento desejado,
  coleta que não rodou não pode virar tabela vazia.
#}
{% macro ler_raw_vagas(fonte) %}
read_json(
    '{{ var("raw_dir") }}/{{ fonte }}/*/*_vagas.jsonl',
    format = 'newline_delimited',
    columns = {
        fonte: 'VARCHAR', board: 'VARCHAR', id_fonte: 'VARCHAR',
        coletado_em: 'TIMESTAMPTZ', execucao: 'VARCHAR', payload: 'JSON'
    }
)
{% endmacro %}

{% macro ler_raw_status() %}
read_json(
    '{{ var("raw_dir") }}/*/*/*_status.jsonl',
    format = 'newline_delimited',
    columns = {
        fonte: 'VARCHAR', board: 'VARCHAR', situacao: 'VARCHAR', qtd_vagas: 'INTEGER',
        detalhe: 'VARCHAR', coletado_em: 'TIMESTAMPTZ', execucao: 'VARCHAR'
    }
)
{% endmacro %}

{#
  Uma linha por vaga (a coleta mais recente) com o histórico de quando foi vista.
#}
{#
  chave: colunas que identificam o anúncio na fonte. No Himalayas o guid já é
  único e a mesma vaga chega pelo feed e pela busca por empresa.
#}
{% macro ultima_versao_com_historico(fonte, chave='board, id_fonte') %}
with bruto as (
    select * from {{ ler_raw_vagas(fonte) }}
),
historico as (
    select
        {{ chave }},
        min(coletado_em) as primeira_coleta_em,
        max(coletado_em) as ultima_coleta_em,
        count(distinct execucao) as qtd_coletas
    from bruto
    group by {{ chave }}
),
ultima as (
    select *
    from bruto
    qualify row_number() over (partition by {{ chave }} order by coletado_em desc, execucao desc) = 1
)
select
    u.board,
    u.id_fonte,
    u.payload,
    u.execucao,
    h.primeira_coleta_em,
    h.ultima_coleta_em,
    h.qtd_coletas
from ultima u
join historico h using ({{ chave }})
{% endmacro %}

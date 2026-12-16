{{ config(tags = ['extracao']) }}
{#
  Lê data/extracao/*.jsonl (python -m extracao.executar). Uma vaga pode ter
  várias linhas (texto mudou, outro modelo ou versão de prompt): vale a mais
  recente. Ler só com a extração parada: a última linha de um arquivo sendo
  escrito pode estar incompleta, e aí o read_json falha.
#}
with bruto as (
    select *
    from read_json(
        '{{ var("extracao_dir") }}/*.jsonl',
        format = 'newline_delimited',
        columns = {
            chave_grupo: 'VARCHAR', hash_texto: 'VARCHAR', modelo: 'VARCHAR', versao_prompt: 'VARCHAR',
            senioridade: 'VARCHAR', extraido_em: 'TIMESTAMPTZ', situacao: 'VARCHAR', detalhe: 'VARCHAR',
            habilidades: 'STRUCT(habilidade VARCHAR, categoria VARCHAR, obrigatoria BOOLEAN, trecho VARCHAR)[]',
            habilidades_rejeitadas: 'STRUCT(habilidade VARCHAR, categoria VARCHAR, obrigatoria BOOLEAN, trecho VARCHAR, motivo VARCHAR)[]',
            senioridade_modelo: 'VARCHAR', anos_experiencia_min: 'INTEGER', anos_experiencia_rejeitado: 'INTEGER',
            formacao: 'VARCHAR',
            meta: 'STRUCT(modelo VARCHAR, versao_prompt VARCHAR, tokens_entrada INTEGER, tokens_saida INTEGER, segundos DOUBLE, done_reason VARCHAR)'
        }
    )
)
select *
from bruto
qualify row_number() over (partition by chave_grupo order by extraido_em desc, versao_prompt desc) = 1

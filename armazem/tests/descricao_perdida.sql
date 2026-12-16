-- Reprova anúncio cuja descrição extraída tem menos de 80% do texto do bruto
-- (todos os campos de descrição, sem tags). Pega campo de texto ignorado,
-- como o Lever com descriptionPlain vazio e o HTML preenchido.
with bruto as (
    select 'lever' as fonte, id_fonte, coletado_em,
        coalesce(payload ->> 'description', '') || ' ' || coalesce(payload ->> 'additional', '') || ' ' ||
        coalesce(list_aggregate(list_transform(
            from_json(coalesce(payload -> 'lists', '[]'), '[{"text":"VARCHAR","content":"VARCHAR"}]'),
            lambda l: coalesce(l.text, '') || ' ' || coalesce(l.content, '')), 'string_agg', ' '), '') as html
    from {{ ler_raw_vagas('lever') }}
    union all
    select 'ashby', id_fonte, coletado_em, coalesce(payload ->> 'descriptionHtml', '') from {{ ler_raw_vagas('ashby') }}
    union all
    select 'himalayas', id_fonte, coletado_em, coalesce(payload ->> 'description', '') from {{ ler_raw_vagas('himalayas') }}
),
ultima as (
    select fonte, id_fonte, length({{ html_para_texto('html') }}) as tam_bruto
    from bruto
    qualify row_number() over (partition by fonte, id_fonte order by coletado_em desc) = 1
)
select v.fonte, v.id_fonte, u.tam_bruto, length(v.descricao_texto) as tam_extraido
from {{ ref('int_vaga_unificada') }} v
join ultima u on u.fonte = v.fonte and u.id_fonte = v.id_fonte
where u.tam_bruto > 0
  and coalesce(length(v.descricao_texto), 0) < 0.8 * u.tam_bruto

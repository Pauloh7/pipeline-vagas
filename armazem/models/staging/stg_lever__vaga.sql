{#
  Lever não tem data de publicação na API pública: createdAt é a criação da
  vaga no Lever. Vai em publicado_em com essa ressalva (ver schema.yml).
#}
with base as (
    {{ ultima_versao_com_historico('lever') }}
),
campos as (
    select
        *,
        payload ->> 'workplaceType' as workplace_type,
        -- minúsculas, '-' vira espaço e espaços repetidos viram um: 'Full-Time' = 'Full time'
        regexp_replace(lower(replace(payload -> 'categories' ->> 'commitment', '-', ' ')), '\s+', ' ', 'g') as commitment,
        payload -> 'categories' ->> 'commitment' as commitment_original,
        payload -> 'salaryRange' as salary_range,
        from_json(coalesce(payload -> 'lists', '[]'), '[{"text":"VARCHAR","content":"VARCHAR"}]') as listas
    from base
)
select
    'lever' as fonte,
    id_fonte,
    board,
    payload ->> 'text' as titulo,
    payload -> 'categories' ->> 'department' as departamento,
    payload -> 'categories' ->> 'team' as time,
    payload -> 'categories' ->> 'location' as local_texto,
    payload ->> 'country' as pais_texto,
    case
        when workplace_type is null or workplace_type = 'unspecified' then 'nao_informado'
        when workplace_type = 'remote' then 'remoto'
        when workplace_type = 'hybrid' then 'hibrido'
        when workplace_type = 'onsite' then 'presencial'
        else 'desconhecido:' || workplace_type
    end as modalidade,
    'campo_da_fonte' as modalidade_origem,
    case
        when commitment is null then 'nao_informado'
        when commitment in ('full time', 'on the road full time') then 'integral'
        when commitment in ('part time', 'on the road part time') then 'meio_periodo'
        when commitment in ('full time/part time', 'full time or part time') then 'integral_ou_meio_periodo'
        when commitment in ('internship', 'internship/co op') then 'estagio'
        when commitment in ('contract', 'contractor', 'contract full time', 'contract part time') then 'contrato'
        when commitment in ('temporary', 'seasonal', 'fixed term') then 'temporario'
        -- 'Homeoffice' (CI&T) descreve o local de trabalho, não o vínculo
        when commitment = 'homeoffice' then 'nao_informado'
        else 'desconhecido:' || commitment_original
    end as tipo_emprego,
    cast(null as varchar[]) as senioridade_fonte,
    case when salary_range is null then 0 else 1 end as qtd_componentes_salario,
    cast(salary_range ->> 'min' as double) as salario_min,
    cast(salary_range ->> 'max' as double) as salario_max,
    salary_range ->> 'currency' as moeda,
    case
        when salary_range is null then null
        when salary_range ->> 'interval' = 'per-year-salary' then 'ano'
        when salary_range ->> 'interval' = 'per-month-salary' then 'mes'
        when salary_range ->> 'interval' = 'bi-week-salary' then 'quinzena'
        when salary_range ->> 'interval' = 'per-week-salary' then 'semana'
        when salary_range ->> 'interval' = 'per-day-wage' then 'dia'
        when salary_range ->> 'interval' = 'per-hour-wage' then 'hora'
        else 'desconhecido:' || (salary_range ->> 'interval')
    end as periodo_salario,
    to_timestamp(cast(payload ->> 'createdAt' as bigint) / 1000.0) as publicado_em,
    payload ->> 'hostedUrl' as url,
    nullif(trim(concat_ws(
        chr(10) || chr(10),
        -- sempre do HTML: o descriptionPlain às vezes traz só o opening (ex. CI&T)
        -- ou vem vazio (tsmg, zoox), com o corpo só no HTML
        nullif({{ html_para_texto("payload ->> 'description'") }}, ''),
        nullif(trim(list_aggregate(
            list_transform(listas, lambda l: trim(coalesce(l.text, '') || chr(10) || {{ html_para_texto('l.content') }})),
            'string_agg', chr(10) || chr(10)
        )), ''),
        nullif({{ html_para_texto("payload ->> 'additional'") }}, '')
    )), '') as descricao_texto,
    primeira_coleta_em,
    ultima_coleta_em,
    qtd_coletas
from campos

with base as (
    {{ ultima_versao_com_historico('ashby') }}
),
campos as (
    select
        *,
        payload ->> 'workplaceType' as workplace_type,
        payload ->> 'employmentType' as employment_type,
        list_filter(
            from_json(
                coalesce(payload -> 'compensation' -> 'summaryComponents', '[]'),
                '[{"compensationType":"VARCHAR","interval":"VARCHAR","currencyCode":"VARCHAR","minValue":"DOUBLE","maxValue":"DOUBLE"}]'
            ),
            lambda c: c.compensationType = 'Salary'
        ) as componentes_salario
    from base
)
select
    'ashby' as fonte,
    id_fonte,
    board,
    payload ->> 'title' as titulo,
    payload ->> 'department' as departamento,
    payload ->> 'team' as time,
    payload ->> 'location' as local_texto,
    payload -> 'address' -> 'postalAddress' ->> 'addressCountry' as pais_texto,
    case
        when workplace_type is null then 'nao_informado'
        when workplace_type = 'Remote' then 'remoto'
        when workplace_type = 'Hybrid' then 'hibrido'
        when workplace_type = 'OnSite' then 'presencial'
        else 'desconhecido:' || workplace_type
    end as modalidade,
    'campo_da_fonte' as modalidade_origem,
    case
        when employment_type is null then 'nao_informado'
        when employment_type = 'FullTime' then 'integral'
        when employment_type = 'PartTime' then 'meio_periodo'
        when employment_type = 'Intern' then 'estagio'
        when employment_type = 'Contract' then 'contrato'
        when employment_type = 'Temporary' then 'temporario'
        else 'desconhecido:' || employment_type
    end as tipo_emprego,
    cast(null as varchar[]) as senioridade_fonte,
    len(componentes_salario) as qtd_componentes_salario,
    componentes_salario[1].minValue as salario_min,
    componentes_salario[1].maxValue as salario_max,
    componentes_salario[1].currencyCode as moeda,
    case
        when len(componentes_salario) = 0 then null
        when componentes_salario[1].interval = '1 YEAR' then 'ano'
        when componentes_salario[1].interval = '1 MONTH' then 'mes'
        when componentes_salario[1].interval = '1 WEEK' then 'semana'
        when componentes_salario[1].interval = '1 DAY' then 'dia'
        when componentes_salario[1].interval = '1 HOUR' then 'hora'
        else 'desconhecido:' || componentes_salario[1].interval
    end as periodo_salario,
    cast(payload ->> 'publishedAt' as timestamptz) as publicado_em,
    payload ->> 'jobUrl' as url,
    payload ->> 'descriptionPlain' as descricao_texto,
    primeira_coleta_em,
    ultima_coleta_em,
    qtd_coletas
from campos

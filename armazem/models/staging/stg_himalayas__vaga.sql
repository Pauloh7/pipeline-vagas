{#
  O Himalayas não tem campo de modalidade. A documentação (himalayas.app/api,
  lida em 16/12/2026) descreve a API como feed de "remote jobs", sem garantir
  vaga a vaga; por isso modalidade_origem = 'documentacao_da_fonte'.
  salaryPeriod vem preenchido mesmo sem salário: só vale com min ou max.
#}
with base as (
    {{ ultima_versao_com_historico('himalayas', chave='id_fonte') }}
),
campos as (
    select
        *,
        payload ->> 'employmentType' as employment_type,
        payload ->> 'salaryPeriod' as salary_period,
        cast(payload ->> 'minSalary' as double) as min_salary,
        cast(payload ->> 'maxSalary' as double) as max_salary,
        from_json(coalesce(payload -> 'locationRestrictions', '[]'), '["VARCHAR"]') as locais,
        from_json(coalesce(payload -> 'seniority', '[]'), '["VARCHAR"]') as senioridade
    from base
)
select
    'himalayas' as fonte,
    id_fonte,
    payload ->> 'companySlug' as board,
    payload ->> 'title' as titulo,
    cast(null as varchar) as departamento,
    cast(null as varchar) as time,
    array_to_string(locais, '; ') as local_texto,
    case when len(locais) = 1 then locais[1] end as pais_texto,
    'remoto' as modalidade,
    'documentacao_da_fonte' as modalidade_origem,
    case
        when employment_type is null then 'nao_informado'
        when employment_type = 'Full Time' then 'integral'
        when employment_type = 'Part Time' then 'meio_periodo'
        when employment_type = 'Intern' then 'estagio'
        when employment_type = 'Contractor' then 'contrato'
        when employment_type = 'Temporary' then 'temporario'
        when employment_type = 'Volunteer' then 'voluntario'
        when employment_type = 'Other' then 'outro'
        else 'desconhecido:' || employment_type
    end as tipo_emprego,
    senioridade as senioridade_fonte,
    case when min_salary is null and max_salary is null then 0 else 1 end as qtd_componentes_salario,
    min_salary as salario_min,
    max_salary as salario_max,
    case when min_salary is null and max_salary is null then null else payload ->> 'currency' end as moeda,
    case
        when min_salary is null and max_salary is null then null
        when salary_period = 'annual' then 'ano'
        when salary_period = 'monthly' then 'mes'
        when salary_period = 'weekly' then 'semana'
        when salary_period = 'daily' then 'dia'
        when salary_period = 'hourly' then 'hora'
        else 'desconhecido:' || coalesce(salary_period, 'nulo')
    end as periodo_salario,
    to_timestamp(cast(payload ->> 'pubDate' as bigint)) as publicado_em,
    payload ->> 'guid' as url,
    nullif({{ html_para_texto("payload ->> 'description'") }}, '') as descricao_texto,
    payload ->> 'companyName' as empresa_nome_fonte,
    to_timestamp(cast(payload ->> 'expiryDate' as bigint)) as expira_em,
    primeira_coleta_em,
    ultima_coleta_em,
    qtd_coletas
from campos

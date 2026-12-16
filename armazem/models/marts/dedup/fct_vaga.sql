with anuncios as (
    select b.chave_grupo, a.*
    from {{ ref('brg_anuncio_vaga') }} b
    join {{ ref('fct_anuncio_vaga') }} a using (chave_vaga)
),
-- Representante: anúncio do ATS antes do Himalayas, depois a menor chave_vaga.
-- Não depende de chave_grupo ser a chave de um anúncio do grupo (a chave é
-- estável entre execuções e pode ser de um anúncio que saiu do grupo).
representante as (
    select *
    from anuncios
    qualify row_number() over (partition by chave_grupo order by (fonte = 'himalayas'), chave_vaga) = 1
),
resumo as (
    select
        chave_grupo,
        count(*) as qtd_anuncios,
        count(distinct fonte) as qtd_fontes,
        list(distinct fonte order by fonte) as fontes,
        list(distinct local_texto order by local_texto) filter (where local_texto is not null) as locais,
        min(publicado_em) as primeira_publicacao_em,
        min(primeira_coleta_em) as primeira_coleta_em,
        max(ultima_coleta_em) as ultima_coleta_em
    from anuncios
    group by chave_grupo
)
select
    r.chave_grupo,
    rep.chave_empresa,
    rep.titulo,
    rep.departamento,
    rep.pais_texto,
    rep.modalidade,
    rep.modalidade_origem,
    rep.tipo_emprego,
    rep.salario_min,
    rep.salario_max,
    rep.moeda,
    rep.periodo_salario,
    rep.chave_vaga as chave_representante,
    rep.fonte as fonte_representante,
    rep.url as url_representante,
    r.qtd_anuncios,
    r.qtd_fontes,
    r.fontes,
    r.locais,
    r.primeira_publicacao_em,
    r.primeira_coleta_em,
    r.ultima_coleta_em
from resumo r
join representante rep using (chave_grupo)

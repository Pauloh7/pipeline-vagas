{#
  Empresa pelo slug. Mesmo slug em fontes diferentes = mesma empresa só
  quando o seed empresa_board diz isso para Ashby/Lever; no Himalayas o slug
  é o dele. Casamento de empresas com slug diferente fica para a
  deduplicação (etapa 3).
#}
select
    md5(empresa_slug) as chave_empresa,
    empresa_slug,
    max(empresa_nome) as empresa_nome,
    list(distinct fonte order by fonte) as fontes,
    count(*) as qtd_anuncios
from {{ ref('int_vaga_unificada') }}
group by empresa_slug

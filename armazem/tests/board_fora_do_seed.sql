-- Todo board Ashby/Lever coletado precisa estar no seed empresa_board.
select distinct fonte, board
from {{ ref('int_vaga_unificada') }}
where fonte in ('ashby', 'lever') and empresa_slug is null

-- Reprova anúncio com salário mínimo acima do máximo, ou período sem valor.
select chave_vaga, fonte, id_fonte, salario_min, salario_max, periodo_salario
from {{ ref('int_vaga_unificada') }}
where (salario_min > salario_max)
   or (periodo_salario is not null and salario_min is null and salario_max is null)
   or (periodo_salario is null and (salario_min is not null or salario_max is not null))

{# Tira tags e as entidades HTML mais comuns. Só para texto corrido. #}
{% macro html_para_texto(coluna) %}
trim(regexp_replace(
    replace(replace(replace(replace(replace(replace(
        regexp_replace({{ coluna }}, '<[^>]+>', ' ', 'g'),
        '&nbsp;', ' '), '&lt;', '<'), '&gt;', '>'), '&quot;', '"'), '&#39;', ''''), '&amp;', '&'),
    '\s+', ' ', 'g'
))
{% endmacro %}

{#
  Grain: job x accepted skill (with evidence in the text).
  spelling: lowercase, no accents and no punctuation (keeps letters of any
  alphabet, digits, + and #): "Node.js" = "nodejs", "inglés" = "inglês".
  Synonyms come from the skill_alias seed ("MS Excel" -> Excel, "Deutsch" -> German),
  checked against the data on 16/12/2026.
#}
with items as (
    select e.job_key, unnest(e.skills) as s
    from {{ ref('stg_extraction__requirement') }} e
    join {{ ref('fct_job') }} j using (job_key)
    where e.status = 'ok'
),
with_spelling as (
    select
        job_key,
        s.skill as original_name,
        regexp_replace(strip_accents(lower(s.skill)), '[^\p{L}\p{N}+#]', '', 'g') as spelling,
        s.category,
        s.required,
        s.evidence
    from items
),
canonical as (
    select
        w.*,
        a.canonical as canonical_name,
        coalesce(
            regexp_replace(strip_accents(lower(a.canonical)), '[^\p{L}\p{N}+#]', '', 'g'),
            w.spelling
        ) as text_key
    from with_spelling w
    left join {{ ref('skill_alias') }} a on a.spelling = w.spelling
)
select
    job_key,
    md5(text_key) as skill_key,
    text_key,
    original_name,
    canonical_name,
    category,
    required,
    evidence
from canonical
where text_key <> ''
qualify row_number() over (partition by job_key, text_key order by required desc, original_name) = 1

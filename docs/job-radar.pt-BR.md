# Radar de vagas

[Voltar ao README](../README.pt-BR.md) · [Read in English](job-radar.md)

```
# profile/profile.json (fora do git): habilidades, anos de experiência, senioridades aceitas, país
.venv/Scripts/python -m analysis.match data/jobs.duckdb profile/profile.json data/analysis/match.json
.venv/Scripts/python -m analysis.focused_search profile/profile.json data/analysis/focused_himalayas.json   # opcional
.venv/Scripts/python -m analysis.broad_search data/jobs.duckdb profile/profile.json data/analysis/broad_search.json   # opcional
.venv/Scripts/python -m analysis.render_page data/analysis/match.json data/analysis/job_radar.html
```

Nada aqui chama API paga.

- **Nota de cada vaga:** peso das habilidades da vaga que o perfil tem ÷ (peso de todas + suavização).
  - O peso é a raridade da habilidade entre as empresas, `log(E / empresas que pedem)`. Habilidade obrigatória pesa 1 e desejável pesa 0,5.
  - A suavização impede que uma vaga com 3 habilidades genéricas fique acima de vagas com 12 em comum.
  - Idiomas não contam a favor.
- **Filtros:** local (aceita o país do perfil ou é remota sem país), senioridade pelo título, anos mínimos e pelo menos 3 habilidades em comum.
- **Lacunas:** habilidades obrigatórias que faltam no perfil, contadas por empresa entre as 300 vagas de maior nota.
- **Busca direta (`focused_search`):** consulta a busca do Himalayas por termos de uma área (aqui, scraping e crawling) e conta as habilidades do perfil no texto da vaga, sem extração por modelo. Existe porque a amostra de boards pode não ter vagas da área: em 16/12/2026, nenhuma das 39 vagas que pediam scraping era de scraping. O título "reverse engineer" só entra quando o texto da vaga fala de scraping ou anti-bot; em 21/12/2026 isso trouxe duas vagas da Zyte, e "bot detection" no título trouxe uma da Bright Data.

- **Empresas brasileiras (`broad_search`):** coleta a API pública da Greenhouse de 14 empresas brasileiras (Arco, BTG Pactual, Stone, C6 Bank, XP, QuintoAndar, Inter, Wellhub, EBANX, VTEX, Jusbrasil, Wildlife, Blip, RD Station) e as issues dos últimos 120 dias de repositórios de vagas no GitHub (backend-br, soujava, frontendbr, CocoaHeadsBrasil, datascience-br). Também Nubank e Belvo (Ashby), Kavak (Lever), Serasa Experian (SmartRecruiters, só Brasil) e BigDataCorp (Workable), achadas pelos links das páginas de carreira. Em 16/12/2026 foram 1.768 vagas. Desde 21/12/2026, também empresas que vendem scraping: Zyte (Workable), Apify, Exa e Firecrawl (Ashby) e ZenRows (Greenhouse), com a plataforma conferida pela API de cada uma. Na busca desse dia elas tinham 121 vagas, nenhuma com Brasil ou América Latina no local; entram para avisar quando abrirem uma. Também duas empresas de anti-bot: Fingerprint (Greenhouse), cujas vagas dizem que contrata remoto "from almost any country", e HUMAN Security (Ashby). Na busca de 21/12/2026 elas tinham 11 e 9 vagas. Ordena pelo peso das habilidades do perfil que aparecem no texto, sem modelo.
- **Sites internacionais (`open_boards`, chamado pelo `broad_search`):** as 5 últimas threads mensais "Who is hiring?" do Hacker News, pela API pública da Algolia, e os feeds RSS do We Work Remotely, cujos termos não tinham cláusula contra leitura automática em 22/12/2026. Cada vaga recebe um alcance: Brasil ou América Latina, mundo todo, remota com o país a conferir, ou fora. O "Anywhere in the World" do We Work Remotely conta como "conferir o país", porque em 22/12/2026 ele também estava em vagas cujo texto só aceita EUA e Canadá. A página filtra por alcance e por vagas cujo texto cita scraping ou crawling. Também desde 22/12/2026: Tavily, YipitData, Similarweb e ZoomInfo (Greenhouse), Perplexity e SEON (Ashby), que têm vagas de coleta de dados, nenhuma aberta ao Brasil nesse dia. A SearchApi (Ashby) e o site de carreiras da Oxylabs, lido pelo sitemap, entraram no mesmo dia e contratam engenheiros de scraping no Brasil. A busca lê todos os locais que a vaga aceita, não só o principal: a SearchApi põe a Lituânia primeiro e o Brasil entre os outros. Por padrão a página mostra só as vagas em que scraping é a função, pelo título, porque empresas que vendem dados da web citam scraping em todas as vagas. A Jobgether é consultada pela API pública dela para assistentes de vagas, com oito termos de scraping, só para vagas que aceitam o Brasil e publicadas nos últimos 90 dias. A API não traz a descrição, então o "Anywhere" dela conta como "conferir o país", e as vagas já lidas no site da empresa são descartadas. A Joom (Workable), cuja equipe da JoomPulse faz scraping de marketplaces, também entrou.
- **freehire (`open_boards`, chamado pelo `broad_search`):** consultado pela API pública, com sete buscas de scraping, só para vagas remotas. Sem chave, a API é gratuita só para uso pessoal e não comercial (lido em 26/12/2026). Ela traz a descrição completa, então dá para achar vaga cujo título não fala em scraping.
  - A página tem um filtro para essas vagas. O texto do freehire precisa citar scraping pelo menos duas vezes, porque uma citação só costuma ser de passagem.
  - "Global" sem país conta como "conferir o país": em 25/12/2026 estava numa vaga que outros sites limitam à Índia.
  - Vagas que ele tirou da Gupy e vagas com mais de dois anos ficam de fora.
  - Se a API ignorar um filtro ou nem todas as páginas forem lidas, a fonte é registrada como erro, não como poucas vagas.
  - Estar listada ali não prova que a vaga continua aberta: confira no site da empresa.
- **Fora por plataforma:** Neoway usa a Gupy; Semantix usa a InHire, que não tem API pública documentada. Escavador, Digesto, Idwall, Infosimples, Webmotors, Turivius, Datarisk, Unico e ClearSale não mostraram a plataforma no HTML da página de carreiras (ou bloquearam o acesso).
- **Gupy, fora:** os termos de uso (versão de 01/07/2026) proíbem "agregar, copiar ou duplicar partes do Gupy Recrutamento e Seleção, incluindo oportunidades de trabalho expiradas".

A página gerada embute o perfil e fica em `data/`, fora do git.

# Job radar

[Back to the README](../README.md) · [Leia em português](job-radar.pt-BR.md)

```
# profile/profile.json (outside git): skills, years of experience, accepted seniorities, country
.venv/Scripts/python -m analysis.match data/jobs.duckdb profile/profile.json data/analysis/match.json
.venv/Scripts/python -m analysis.focused_search profile/profile.json data/analysis/focused_himalayas.json   # optional
.venv/Scripts/python -m analysis.broad_search data/jobs.duckdb profile/profile.json data/analysis/broad_search.json   # optional
.venv/Scripts/python -m analysis.render_page data/analysis/match.json data/analysis/job_radar.html
```

Nothing here calls a paid API.

- **Score of each job:** weight of the job's skills that the profile has ÷ (weight of all of them + smoothing).
  - The weight is the skill's rarity among companies, `log(C / companies that ask for it)`. A required skill weighs 1 and a preferred one 0.5.
  - The smoothing keeps a job with 3 generic skills from ranking above jobs with 12 in common.
  - Spoken languages do not count in favor.
- **Filters:** location (accepts the profile's country or is remote with no country), seniority from the title, minimum years and at least 3 skills in common.
- **Gaps:** required skills missing from the profile, counted by company among the 300 jobs with the highest score.
- **Direct search (`focused_search`):** queries the Himalayas search with terms from one field (here, scraping and crawling) and counts the profile skills in the job text, without model extraction. It exists because the board sample may have no jobs in the field: on 2026-12-16, none of the 39 jobs that asked for scraping was a scraping job. The title "reverse engineer" only counts when the job text talks about scraping or anti-bot; on 2026-12-21 that brought two Zyte jobs, and "bot detection" in the title brought one from Bright Data.
- **Brazilian companies (`broad_search`):** collects the public Greenhouse API of 14 Brazilian companies (Arco, BTG Pactual, Stone, C6 Bank, XP, QuintoAndar, Inter, Wellhub, EBANX, VTEX, Jusbrasil, Wildlife, Blip, RD Station) and the issues from the last 120 days of job repositories on GitHub (backend-br, soujava, frontendbr, CocoaHeadsBrasil, datascience-br). Also Nubank and Belvo (Ashby), Kavak (Lever), Serasa Experian (SmartRecruiters, Brazil only) and BigDataCorp (Workable), found through the links on their careers pages. On 2026-12-16 that came to 1,768 jobs. Since 2026-12-21, also companies that sell scraping: Zyte (Workable), Apify, Exa and Firecrawl (Ashby) and ZenRows (Greenhouse), with the platform checked through each one's API. In that day's search they had 121 jobs, none with Brazil or Latin America in the location; they are there to flag when they open one. Also two anti-bot companies: Fingerprint (Greenhouse), whose job texts say it hires remotely "from almost any country", and HUMAN Security (Ashby). In the 2026-12-21 search they had 11 and 9 jobs. It ranks by the weight of the profile skills that show up in the text, with no model.
- **International boards (`open_boards`, called by `broad_search`):** the last 5 monthly "Who is hiring?" threads on Hacker News, through the public Algolia API, and the RSS feeds of We Work Remotely, whose terms had no clause against automated reading on 2026-12-22. Each job gets a reach: Brazil or Latin America, worldwide, remote with the country to be checked, or outside. We Work Remotely's "Anywhere in the World" counts as "check the country", because on 2026-12-22 it was also on jobs whose text only accepts the US and Canada. The page filters by reach and by jobs whose text mentions scraping or crawling. Also since 2026-12-22: Tavily, YipitData, Similarweb and ZoomInfo (Greenhouse), Perplexity and SEON (Ashby), which have data collection jobs, none of them open to Brazil on that day. SearchApi (Ashby) and the Oxylabs careers site, read through its sitemap, were added on the same day and do hire scraping engineers in Brazil. All the locations a job accepts are read, not only the main one: SearchApi lists Lithuania first and Brazil among the others. By default the page shows only the jobs where scraping is the role, judged by the title, because companies that sell web data mention scraping in every opening. Jobgether is searched through its public API for job assistants, with eight scraping terms, only for jobs that accept Brazil and were posted in the last 90 days. The API gives no description, so its "Anywhere" counts as "check the country", and jobs already read from the company board are dropped. Joom (Workable), whose JoomPulse team scrapes marketplaces, was added too.
- **freehire (`open_boards`, called by `broad_search`):** searched through its public API with seven scraping queries, only for remote jobs. Without a key, the API is free for personal and non-commercial use only (read on 2026-12-26). It gives the full description, so a job whose title does not say scraping can still be found.
  - The page has a filter for those jobs. A freehire text has to name scraping at least twice, because one mention is often a passing remark.
  - "Global" with no country counts as "check the country": on 2026-12-25 it was on a job that other boards limit to India.
  - Jobs it took from Gupy and jobs older than two years are left out.
  - If the API ignores a filter or not every page is read, the source is recorded as an error, not as a small number of jobs.
  - Being listed there does not prove a job is still open: check it at the company's site.
- **Left out by platform:** Neoway uses Gupy; Semantix uses InHire, which has no documented public API. Escavador, Digesto, Idwall, Infosimples, Webmotors, Turivius, Datarisk, Unico and ClearSale did not show the platform in the HTML of their careers page (or blocked access).
- **Gupy, left out:** its terms of use (version of 2026-07-01) forbid aggregating, copying or duplicating parts of the service, including expired job openings.

The generated page embeds the profile and stays in `data/`, outside git.

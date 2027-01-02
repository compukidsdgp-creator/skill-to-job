# Skill to Job

The engine behind [pythonforai.in/skill-to-job.html](https://pythonforai.in/skill-to-job.html). Every night it reads the open jobs of companies in India and writes small open files: title, company, city, link, years of experience and the skills that the text names. No job text is copied, and no data of visitors is collected anywhere.

- `engine.py` collects, cleans, checks and guards. `boards.json` lists the companies, `skills.json` the words that stand for a skill.
- `finder.py` looks at about 60 new company websites a night (list: `seeds.json`, by hand and from Wikidata, CC0) and writes what it found into `data/sites.json` and `found.json`. `readers.py` reads career pages with JobPosting notes and public Zoho Recruit career sites.
- `data/openings.json` is what the website reads. `data/history.csv` shows the growth.
- `official.json` holds hand-checked links to government exams, apprenticeships and employers that do not allow programs.

**Rules.** Only public boards and career sites whose rules for programs (robots.txt) allow it and whose terms, as far as we found them, do not forbid it. Our own name in every request, pauses between pages, no login, no detours. The finder asks robots.txt first, opens at most 7 pages of a company with 2 seconds between them, and a refusal (robots.txt, terms or a closed door) is final. A company site without a page of terms waits until a person has looked. SmartRecruiters, Naukri, LinkedIn and Indeed are not read.

**Your company should not be listed, or something is wrong?** Open an issue here, and it is removed within a day.

Tests: `pip install requests pytest`, then `pytest -q`. Licence of the code: MIT.

# Skill to Job

The engine behind [pythonforai.in/skill-to-job.html](https://pythonforai.in/skill-to-job.html). Every night it reads the open jobs of companies in India and writes small open files: title, company, city, link, years of experience and the skills that the text names. No job text is copied, and no data of visitors is collected anywhere.

- `engine.py` collects, cleans, checks and guards. `boards.json` lists the companies, `skills.json` the words that stand for a skill.
- `data/openings.json` is what the website reads. `data/history.csv` shows the growth.
- `official.json` holds hand-checked links to government exams, apprenticeships and employers that do not allow programs.

**Rules.** Only public boards and career sites whose rules for programs (robots.txt) allow it and whose terms, as far as we found them, do not forbid it. Our own name in every request, pauses between pages, no login, no detours. SmartRecruiters, Naukri, LinkedIn and Indeed are not read.

**Your company should not be listed, or something is wrong?** Open an issue here, and it is removed within a day.

Tests: `pip install requests pytest`, then `pytest -q`. Licence of the code: MIT.

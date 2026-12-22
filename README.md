# AZ-104 study log

A day-by-day study program for **Exam AZ-104: Microsoft Azure Administrator**, from 31 December 2026 to early March 2027. Each morning at 09:00 a coach (Claude) plans the day, writes cheat notes, and runs a short quiz once the session is done. Every curriculum, note, quiz, and mistake is kept here so it can be revisited.

## How a day works

| Day | Read | Watch | Quiz | Total |
|---|---|---|---|---|
| Monday to Friday | about 20 min of Microsoft Learn | about 20 min of John Savill | 5 questions | 40-50 min |
| Saturday and Sunday | about 35 min | about 30 min | 8 questions (Sunday: 10, weekly review) | 70-80 min |

The planner splits each day in proportion to what is left of the current topic, so most days have some reading and some video. Work that gets skipped carries over to the next day. Every second weekend there is an optional lab session of 2 to 4 hours with Microsoft's official AZ-104 labs. Wrong answers go to [review/mistakes.md](review/mistakes.md) and come back as re-worded questions until they are answered right.

## Progress

<!-- status:start -->
Study days completed: **0**. Quiz accuracy: **no quizzes yet**. Open mistakes to revisit: **0**. Labs done: **0 of 14**. Projected finish: **27 Feb 2027**.

| Block | Topic | Reading | Video |
|---|---|---|---|
| B01 | Azure foundations and tooling | 0% | 0% |
| B02 | Microsoft Entra ID | 0% | 0% |
| B03 | Governance | 0% | 0% |
| B04 | Virtual networks | 0% | 0% |
| B05 | Name resolution, load balancing, and Network Watcher | 0% | 0% |
| B06 | Storage | 0% | 0% |
| B07 | Virtual machines | 0% | 0% |
| B08 | App Service and containers | 0% | 0% |
| B09 | Monitoring | 0% | 0% |
| B10 | Backup and disaster recovery | 0% | 0% |
| B11 | Final review | 0% | 0% |
| B12 | Exam readiness | 0% | 0% |
<!-- status:end -->

Full forecast: [PLAN.md](PLAN.md). Daily files: [days/](days/).

## Sources

- **Reading:** the six official [AZ-104 learning paths](https://learn.microsoft.com/en-us/training/courses/az-104t00) on Microsoft Learn, plus official modules and docs for exam objectives the paths do not cover (Bicep, Bastion, private endpoints, Container Registry and Container Apps, alerts, Site Recovery, cost management, and more). Everything is checked against the [skills measured as of April 17, 2026](syllabus/exam-skills.md).
- **Video:** [John Savill's Technical Training](https://www.youtube.com/channel/UCpIn7ox7j7bH_OFj7tYouOQ): chapters of the [Azure Master Class](https://youtube.com/playlist?list=PLlVtbbG169nGccbp8VSpAozu3w9xSQJoY) chosen for AZ-104, then the [AZ-104 Study Cram v2](https://www.youtube.com/watch?v=0Knf9nub4-k) as the final review. His [AZ-104 playlist](https://youtube.com/playlist?list=PLlVtbbG169nGlGPWs9xaLKT1KfwqREHbs) and [whiteboard](https://github.com/johnthebrit/CertificationMaterials/blob/main/whiteboards/AZ-104-Whiteboard-v2.png) are worth bookmarking.
- **Labs:** [MicrosoftLearning/AZ-104-MicrosoftAzureAdministrator](https://microsoftlearning.github.io/AZ-104-MicrosoftAzureAdministrator/). They need an Azure subscription. Create the [Azure free account](https://azure.microsoft.com/free) the week of the first lab weekend, because its credit expires after 30 days. Set a budget alert first, and delete each lab's resource groups the same day.
- **Exam readiness:** the official [practice assessment](https://aka.ms/AZ104-PA) and the [exam sandbox](https://aka.ms/examdemo).

The full list, with every unit, minute count, and video timestamp, is in [syllabus/syllabus.md](syllabus/syllabus.md).

## Tools

```sh
python3 tools/build_queue.py           # rescan Microsoft Learn, YouTube chapters and labs; rebuild syllabus/
python3 tools/planner.py today         # plan today (the 09:00 routine runs this)
python3 tools/planner.py refresh       # rewrite PLAN.md and the progress table
```

`syllabus/sources.json` is the hand-curated input. `CLAUDE.md` holds the coach's routines. Python 3.9 or later, standard library only.

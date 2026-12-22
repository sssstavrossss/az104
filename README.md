# AZ-104 study log

A day-by-day study program for **Exam AZ-104: Microsoft Azure Administrator**, from 31 December 2026 to early March 2027. Each morning at 09:00 a coach (Claude) plans the day and writes cheat notes, then runs an exam-style quiz once the session is done. Every curriculum, note, quiz, and mistake is kept here so it can be revisited.

## How a day works

| Day | Read | Watch | Study total | Quiz (extra) |
|---|---|---|---|---|
| Monday to Friday | about 20 min of Microsoft Learn | about 20 min of John Savill | 40-45 min | 10 questions, about 15 min |
| Saturday and Sunday | about 35 min | about 30 min | 65-70 min | 20 questions, about 30 min (Sunday: weekly review) |

The planner splits each day in proportion to what is left of the current topic, so most days have some reading and some video. Work that gets skipped carries over to the next day. Every second weekend there is an optional lab session of 2 to 4 hours with Microsoft's official AZ-104 labs.

The quizzes copy the real exam: scenario questions with exhibits, multiple choice, "select two", Yes/No statements, hot areas, build lists, problem-solution sets, and case studies. Wrong answers go to [review/mistakes.md](review/mistakes.md) and come back as reworded questions until they are answered right.

## After the material

1. **Domain reviews:** one day for each of the five exam domains, with no new material. Reread the cheat notes, then a quiz on the whole domain.
2. **Official practice assessment**, first attempt, on a weekend.
3. **Exam week:** two 50-question mock exams timed at 100 minutes, a drill on the weakest domain, the legacy and the current official practice assessments, and a sweep of every exam trap and past mistake. Practice assessment days take about 75 minutes and mock days about 100.

## Days off

Tell the coach in the thread ("off tomorrow", "off 3 to 5 Feb"). Each day off moves the plan back by a day, and so does a missed day. The coach also reminds you of what is coming: lab weekends, the Azure free account before the first one, and booking the exam about four weeks before the end.

## Progress

<!-- status:start -->
Study days completed: **0**. Quiz accuracy: **no quizzes yet**. Open mistakes to revisit: **0**. Labs done: **0 of 14**. Final days: **0 of 12**. Projected end of exam week: **06 Mar 2027**. Exam: **not booked yet**.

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
- **Exam readiness:** the [exam sandbox](https://aka.ms/examdemo) and the official practice assessment, both the [current version](https://aka.ms/AZ104-PA) and the [legacy Learn version](https://aka.ms/AZ104-LearnPA).

The full list, with every unit, minute count, and video timestamp, is in [syllabus/syllabus.md](syllabus/syllabus.md).

## Tools

```sh
python3 tools/build_queue.py           # rescan Microsoft Learn, YouTube chapters and labs; rebuild syllabus/
python3 tools/planner.py today         # plan today (the 09:00 routine runs this)
python3 tools/planner.py off --date D  # a day off (add --to D2 for a range)
python3 tools/planner.py refresh       # rewrite PLAN.md and the progress table
```

`syllabus/sources.json` is the hand-curated input. `CLAUDE.md` holds the coach's routines. Python 3.9 or later, standard library only.

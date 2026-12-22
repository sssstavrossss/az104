#!/usr/bin/env python3
"""Daily AZ-104 planner. State lives in progress.json; the study queue in syllabus/queue.json.

  python3 tools/planner.py today [--date YYYY-MM-DD] [--replan]
      Plan the day (idempotent: an existing plan is returned unchanged) and print it as JSON.
  python3 tools/planner.py complete [--date D] [--skip ID ...] [--score 8/10]
      Mark the day's items done (except --skip) and record the quiz score.
  python3 tools/planner.py labs --done LAB_01 [LAB_02a ...] [--date D]
      Record labs you finished.
  python3 tools/planner.py off --date D [--to D2] [--undo]
      Mark days off, or undo that. Unfinished work moves to the next study day.
  python3 tools/planner.py exam --date D | --clear
      Record the booked exam date. The daily reminders count down to it.
  python3 tools/planner.py refresh
      Rewrite PLAN.md (forecast to the end of exam week) and the status block in README.md.

After the material come the final days (syllabus/queue.json "final_days"): domain reviews, the official
practice assessment, then exam week. They run in order, one a day, so each day off moves the end by a day.
"""
import argparse
import datetime as dt
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, "syllabus", "queue.json")
PROGRESS = os.path.join(ROOT, "progress.json")
MISTAKES = os.path.join(ROOT, "review", "mistakes.md")
PLAN_MD = os.path.join(ROOT, "PLAN.md")
README = os.path.join(ROOT, "README.md")
TAIL_MINUTES = 6  # never leave a module's last few minutes for tomorrow
LAB_NOTICE_DAYS = 6  # announce a lab weekend this many days ahead
BOOK_EXAM_DAYS = 28  # ask to book the exam once the projected end is this close
FINAL_LOOKAHEAD = 3  # a final day may move ahead of at most this many others - 1 to suit a weekend or weekday
DAY = dt.timedelta(days=1)


def load():
    return json.load(open(QUEUE)), json.load(open(PROGRESS))


def save(progress):
    with open(PROGRESS, "w") as f:
        json.dump(progress, f, indent=1)
        f.write("\n")


def parse_date(s):
    return dt.date.fromisoformat(s) if s else dt.date.today()


def day_type(d):
    return "weekend" if d.weekday() >= 5 else "weekday"


def minutes(items):
    return sum(i["minutes"] for i in items)


# ---------- packing (pure) ----------

def take(items, limit, slack=5):
    """Take items in order while the total stays within limit. The first item may overrun by `slack`.
    A module's last few minutes are never left for tomorrow."""
    out, total, i = [], 0, 0
    while i < len(items):
        it = items[i]
        if total + it["minutes"] <= limit or (not out and it["minutes"] <= limit + slack):
            out.append(it)
            total += it["minutes"]
            i += 1
            continue
        mod = out[-1].get("module_uid") if out else None
        j = i
        while mod and j < len(items) and items[j].get("module_uid") == mod:
            j += 1
        tail = items[i:j]
        if tail and sum(t["minutes"] for t in tail) <= TAIL_MINUTES:
            out.extend(tail)
        break
    return out


def plan_day(d, queue, done_r, done_v, settings):
    """Return (reading, video) for date d given the sets of finished item ids."""
    blocks = [b["id"] for b in queue["blocks"]]
    review = {b["id"] for b in queue["blocks"] if b["review"]}
    bidx = {b: i for i, b in enumerate(blocks)}
    budget = settings["budgets"][day_type(d)]
    tol = settings["tolerance"]
    cap = budget["cap"]

    rem_r = [i for i in queue["reading"] if i["id"] not in done_r]
    rem_v = [v for v in queue["video"] if v["id"] not in done_v]
    learn_r = [i for i in rem_r if i["block"] not in review]
    learn_v = [v for v in rem_v if v["block"] not in review]

    if not learn_r and not learn_v:  # final review: the cram first, then the exam sandbox once it fits
        video = take(rem_v, cap - tol)
        left = cap - minutes(video)
        reading = take([i for i in rem_r if i["minutes"] <= left], left, slack=0) if left >= 10 else []
        return reading, video

    # Split the day in proportion to what is left of the current block, so its video
    # spreads over all of its days instead of running out early.
    cur = bidx[(learn_r or learn_v)[0]["block"]]
    block_r = minutes(i for i in learn_r if bidx[i["block"]] == cur)
    block_v = minutes(v for v in learn_v if bidx[v["block"]] <= cur)
    total = budget["read"] + budget["watch"]
    v_target = 0
    if block_v:
        v_target = min(budget["watch"] + 10, max(10, int(round(total * block_v / float(block_r + block_v)))))
    reading = take(learn_r, total - v_target + tol) if learn_r else []
    top = max([bidx[i["block"]] for i in reading] or [cur])
    eligible = [v for v in learn_v if bidx[v["block"]] <= top]
    v_limit = min(v_target + tol, cap - minutes(reading))
    video = take(eligible, v_limit, slack=5 if v_limit == v_target + tol else 0) if v_target else []
    spare = cap - minutes(reading) - minutes(video)
    if spare >= 8:  # video for this topic ran short: read more
        reading += take(learn_r[len(reading):], spare, slack=0)
    spare = cap - minutes(reading) - minutes(video)
    if not learn_r[len(reading):] and spare >= 8:  # reading finished: watch more
        seen = {v["id"] for v in video}
        video += take([v for v in learn_v if v["id"] not in seen], spare, slack=0)
    return reading, video


def plan_labs(d, queue, done, settings):
    """On Saturdays at least min_gap days after the last lab weekend (done or only offered), suggest labs
    whose topics are covered."""
    if d.weekday() != 5:
        return []
    rules = settings["labs"]
    earlier = [x for x in done["lab_days"] if x < d.isoformat()]
    if earlier and (d - dt.date.fromisoformat(max(earlier))).days < rules["min_gap_days"]:
        return []
    finished_blocks = {b["id"] for b in queue["blocks"]
                       if all(i["id"] in done["reading"] for i in queue["reading"] if i["block"] == b["id"])}
    eligible = [l for l in queue["labs"] if l["id"] not in done["labs"] and l["after"] in finished_blocks]
    out, total = [], 0
    for l in eligible:
        if out and total + l["minutes"] > rules["max_minutes"]:
            break
        out.append(l)
        total += l["minutes"]
    return out if total >= rules["min_minutes"] else []


def next_final_day(d, queue, done_final):
    """The next final day in order, except that a long session marked weekend goes on a weekend when one
    is among the next few, and a weekday skips past it the same way."""
    left = [t for t in queue["final_days"] if t["id"] not in done_final]
    fits = [t for t in left[:FINAL_LOOKAHEAD] if bool(t.get("weekend")) == (day_type(d) == "weekend")]
    return (fits or left or [None])[0]


def material_left(queue, done):
    return (any(i["id"] not in done["reading"] for i in queue["reading"])
            or any(v["id"] not in done["video"] for v in queue["video"]))


def anything_left(queue, done):
    """Material or final days. Labs are extra: any still open at the end of exam week are dropped."""
    return material_left(queue, done) or any(t["id"] not in done["final"] for t in queue["final_days"])


def plan(d, queue, done, settings):
    """Everything for date d, given what is done: material (reading and video) or one final day, plus labs."""
    reading, video = plan_day(d, queue, done["reading"], done["video"], settings)
    labs = plan_labs(d, queue, done, settings)
    final = None if reading or video else next_final_day(d, queue, done["final"])
    return {"reading": reading, "video": video, "labs": labs, "final": final}


def has_study(row):
    return bool(row["reading"] or row["video"] or row["final"])


# ---------- state ----------

def done_sets(progress):
    """What is finished, plus lab_days: every date a lab weekend was offered or a lab was done."""
    d = progress["done"]
    return {"reading": set(d["reading"]), "video": set(d["video"]), "labs": dict(d["labs"]),
            "final": set(d["final"]),
            "lab_days": {k for k, v in progress["days"].items() if v["labs"]} | set(d["labs"].values())}


def mark_done(done, row):
    done["reading"] |= {i["id"] for i in row["reading"]}
    done["video"] |= {v["id"] for v in row["video"]}
    for l in row["labs"]:
        done["labs"][l["id"]] = row["date"].isoformat()
        done["lab_days"].add(row["date"].isoformat())
    if row["final"]:
        done["final"].add(row["final"]["id"])


def day_items(day):
    return day["reading"] + day["video"] + ([day["final"]] if day.get("final") else [])


def to_row(key, day, queue):
    """A stored day plan (ids) as a forecast row (full items)."""
    idx = {i["id"]: i for i in queue["reading"] + queue["video"] + queue["labs"] + queue["final_days"]}
    return {"date": dt.date.fromisoformat(key), "day": day["day"], "off": False,
            "reading": [idx[i] for i in day["reading"]], "video": [idx[i] for i in day["video"]],
            "labs": [idx[i] for i in day["labs"]], "final": idx[day["final"]] if day.get("final") else None}


def day_number(progress, key):
    """Study days are numbered in sequence; days off get no number."""
    earlier = [v["day"] for k, v in progress["days"].items() if k < key]
    return max(earlier) + 1 if earlier else 1


def next_study_day(d, progress):
    n = d + DAY
    while n.isoformat() in progress["off_days"]:
        n += DAY
    return n


def open_mistakes():
    if not os.path.exists(MISTAKES):
        return 0
    return len(re.findall(r"^- \*\*Status:\*\* open", open(MISTAKES).read(), re.M))


def quiz_spec(d, settings, final):
    """The day's quiz size. A final day can set its own (0 on practice assessment days, 50 for a mock)."""
    if final and final["quiz_questions"] is not None:
        return {"questions": final["quiz_questions"], "reasks": final["reasks"]}
    return dict(settings["quiz"][day_type(d)])


# ---------- forecast and reminders ----------

def forecast(queue, progress, d=None):
    """Rows from date d (default today) to the end of exam week, assuming every day gets done."""
    start = dt.date.fromisoformat(progress["start_date"])
    d = max(start, d or dt.date.today())
    done = done_sets(progress)
    rows = []
    entry = progress["days"].get(d.isoformat())
    if entry and entry["status"] == "planned":  # today's open plan is the first row
        row = to_row(d.isoformat(), entry, queue)
        if has_study(row):
            rows.append(row)
            mark_done(done, row)
    if entry:
        d += DAY
    number = day_number(progress, d.isoformat())
    off = set(progress["off_days"])
    for _ in range(400):
        if not anything_left(queue, done):
            break
        if d.isoformat() in off:
            rows.append({"date": d, "day": None, "off": True, "reading": [], "video": [], "labs": [], "final": None})
        else:
            row = dict(plan(d, queue, done, progress["settings"]), date=d, day=number, off=False)
            if has_study(row):
                rows.append(row)
                mark_done(done, row)
                number += 1
        d += DAY
    return rows


def reminders(d, queue, progress):
    """One-line reminders for the morning message: an upcoming lab weekend and the exam booking."""
    rows = forecast(queue, progress, d)
    out = []
    lab = next((r for r in rows if d < r["date"] <= d + LAB_NOTICE_DAYS * DAY and r["labs"]), None)
    if lab:
        msg = "Lab weekend on %s: %s, about %d min (extra)." % (
            lab["date"].strftime("%a %d %b"), ", ".join(l["id"] for l in lab["labs"]), minutes(lab["labs"]))
        if not done_sets(progress)["lab_days"]:
            msg += (" Before then, create an Azure free account (https://azure.microsoft.com/free) "
                    "and set a cost budget with an email alert.")
        out.append(msg)
    study = [r for r in rows if not r["off"]]
    end = study[-1]["date"] if study else d
    exam = progress.get("exam_date")
    if exam:
        e = dt.date.fromisoformat(exam)
        left = (e - d).days
        if left >= 0:
            out.append("Exam on %s: %s." % (e.strftime("%a %d %b"),
                       {0: "today, good luck", 1: "tomorrow"}.get(left, "%d days to go" % left)))
        if study and d <= e <= end:
            out.append("The exam is before the projected end of exam week (%s). Move the exam or tell me "
                       "which days to drop." % end.strftime("%a %d %b"))
    elif not study:
        out.append("Exam week is done: book the exam now (%s), then tell me the date." % queue["exam"]["certification"])
    elif (end - d).days <= BOOK_EXAM_DAYS:
        out.append("Book the exam for a day or two after %s, the projected end of exam week (%s). "
                   "Then tell me the date." % (end.strftime("%a %d %b"), queue["exam"]["certification"]))
    return out


# ---------- commands ----------

def cmd_today(args):
    queue, progress = load()
    d = parse_date(args.date)
    start = dt.date.fromisoformat(progress["start_date"])
    if d < start:
        print(json.dumps({"status": "not_started", "start_date": progress["start_date"], "days_to_go": (start - d).days}))
        return
    key = d.isoformat()
    for k, v in progress["days"].items():  # past days that were planned but never completed
        if k < key and v["status"] == "planned":
            v["status"] = "missed"
    if key in progress["off_days"]:
        save(progress)
        print(json.dumps({"status": "off", "date": key, "weekday": d.strftime("%A"),
                          "next_study_day": next_study_day(d, progress).isoformat(),
                          "reminders": reminders(d, queue, progress)}, indent=1))
        return
    if args.replan:
        progress["days"].pop(key, None)
    if key not in progress["days"]:
        p = plan(d, queue, done_sets(progress), progress["settings"])
        progress["days"][key] = {
            "day": day_number(progress, key), "type": day_type(d),
            "reading": [i["id"] for i in p["reading"]], "video": [v["id"] for v in p["video"]],
            "labs": [l["id"] for l in p["labs"]], "final": p["final"]["id"] if p["final"] else None,
            "status": "planned", "quiz": None,
        }
    save(progress)
    day = progress["days"][key]
    row = to_row(key, day, queue)
    blocks = {b["id"]: b for b in queue["blocks"]}
    earlier = [k for k in progress["days"] if k < key]
    prev = progress["days"][max(earlier)] if earlier else None
    carried = sorted({i for k in earlier for i in day_items(progress["days"][k])} & set(day_items(day)))
    out = {
        "date": key, "weekday": d.strftime("%A"), "day": day["day"], "type": day["type"], "status": day["status"],
        "budget": progress["settings"]["budgets"][day["type"]],
        "quiz": quiz_spec(d, progress["settings"], row["final"]),
        "weekly_review": d.weekday() == 6 and not row["final"],
        "blocks": [blocks[b] for b in sorted({i["block"] for i in row["reading"] + row["video"]})],
        "reading": row["reading"], "video": row["video"], "labs": row["labs"],
        "minutes": {"read": minutes(row["reading"]), "watch": minutes(row["video"])},
        "final_day": row["final"],
        "previous_day": {"date": max(earlier), "status": prev["status"]} if prev else None,
        "carried_over": carried, "open_mistakes": open_mistakes(),
        "reminders": reminders(d, queue, progress),
        "finished": not has_study(row),
    }
    print(json.dumps(out, indent=1))


def cmd_complete(args):
    queue, progress = load()
    key = parse_date(args.date).isoformat()
    day = progress["days"].get(key)
    if not day:
        raise SystemExit("No plan for %s; run `today` first." % key)
    skip = set(args.skip or [])
    unknown = skip - set(day_items(day))
    if unknown:
        raise SystemExit("Not in the plan for %s: %s" % (key, sorted(unknown)))
    for kind in ("reading", "video"):
        have = set(progress["done"][kind])
        progress["done"][kind] += [i for i in day[kind] if i not in skip and i not in have]
    final = day.get("final")
    if final and final not in skip and final not in progress["done"]["final"]:
        progress["done"]["final"].append(final)
    day["status"] = "partial" if skip else "done"
    day["skipped"] = sorted(skip)
    if args.score:
        c, t = (int(x) for x in args.score.split("/"))
        day["quiz"] = {"correct": c, "total": t}
    save(progress)
    refresh(queue, progress)
    print("%s marked %s%s" % (key, day["status"], " (quiz %s)" % args.score if args.score else ""))


def cmd_labs(args):
    queue, progress = load()
    key = parse_date(args.date).isoformat()
    ids = {l["id"] for l in queue["labs"]}
    bad = set(args.done) - ids
    if bad:
        raise SystemExit("Unknown labs: %s (known: %s)" % (sorted(bad), sorted(ids)))
    for l in args.done:
        progress["done"]["labs"][l] = key
    save(progress)
    refresh(queue, progress)
    print("labs done:", ", ".join(args.done))


def cmd_off(args):
    queue, progress = load()
    first = parse_date(args.date)
    last = parse_date(args.to) if args.to else first
    if last < first:
        raise SystemExit("--to is before --date")
    keys = [(first + i * DAY).isoformat() for i in range((last - first).days + 1)]
    off = set(progress["off_days"])
    if args.undo:
        off -= set(keys)
    else:
        finished = [k for k in keys if progress["days"].get(k, {}).get("status") in ("done", "partial")]
        if finished:
            raise SystemExit("Already studied on %s; not marking it off." % ", ".join(finished))
        for k in keys:  # an unfinished plan for that day is dropped; its work moves to the next study day
            progress["days"].pop(k, None)
        off |= set(keys)
    progress["off_days"] = sorted(off)
    save(progress)
    finish = refresh(queue, progress)
    print("%s %s; projected end of exam week %s" % (
        "back on" if args.undo else "off", ", ".join(keys), finish))


def cmd_exam(args):
    queue, progress = load()
    progress["exam_date"] = None if args.clear else parse_date(args.date).isoformat()
    save(progress)
    refresh(queue, progress)
    print("exam date:", progress["exam_date"] or "cleared")


# ---------- PLAN.md and README status ----------

def fmt_ts(s):
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    return "%d:%02d:%02d" % (h, m, sec) if h else "%d:%02d" % (m, sec)


def short_video(title):
    t = re.sub(r"^Azure Master Class (v\d) - (Part|Module) (\d+) - ", r"Master Class \1 #\3 ", title)
    return t.replace("AZ-104 Administrator Associate Study Cram v2", "AZ-104 Study Cram v2")


def summarize_reading(items):
    groups = []
    for i in items:
        name = i["module"] if i.get("module_uid") else i["title"]
        if groups and groups[-1][0] == name:
            groups[-1][1] += 1
        else:
            groups.append([name, 1])
    return "; ".join("%s (%d units)" % (n, c) if c > 1 else n for n, c in groups)


def summarize_video(items):
    groups = []
    for v in items:
        if groups and groups[-1]["video"] == v["video"] and groups[-1]["end"] == v["start"]:
            groups[-1]["end"] = v["end"]
        else:
            groups.append({"video": v["video"], "title": v["video_title"], "start": v["start"], "end": v["end"]})
    return "; ".join("%s %s-%s" % (short_video(g["title"]), fmt_ts(g["start"]), fmt_ts(g["end"])) for g in groups)


def plan_row(r):
    date = r["date"].strftime("%a %d %b")
    if r["off"]:
        return "| - | %s | - | Day off | - | |" % date
    if r["final"]:
        block = r["final"]["stage"]
        read, read_min = r["final"]["title"], r["final"]["minutes"]
    else:
        block = ", ".join(sorted({i["block"] for i in r["reading"] + r["video"]})) or "-"
        read, read_min = summarize_reading(r["reading"]) or "-", minutes(r["reading"])
    return "| %d | %s | %s | %s (%d min) | %s (%d min) | %s |" % (
        r["day"], date, block, read, read_min, summarize_video(r["video"]) or "-", minutes(r["video"]),
        ", ".join("%s (%d min)" % (l["id"], l["minutes"]) for l in r["labs"]))


def refresh(queue=None, progress=None):
    if queue is None:
        queue, progress = load()
    rows = forecast(queue, progress)
    study = [r for r in rows if not r["off"]]
    last = study[-1] if study else None
    exam = progress.get("exam_date")
    lines = ["# Study plan forecast", "",
             "Generated by `tools/planner.py` on %s. It assumes every remaining day gets done. Skipped or missed "
             "work carries forward and days off push everything back, so the dates shift when life happens. Only "
             "today's row is final: each morning's curriculum is planned that day." % dt.date.today().isoformat(), ""]
    if last:
        lines += ["**Projected end of exam week:** %s (Day %d). %s" % (
            last["date"].strftime("%a %d %b %Y"), last["day"],
            "Exam booked for %s." % dt.date.fromisoformat(exam).strftime("%a %d %b %Y") if exam
            else "Book the exam for a day or two after that."), ""]
    lines += ["| Day | Date | Block | Read | Watch | Lab (extra) |", "|---|---|---|---|---|---|"]
    lines += [plan_row(r) for r in rows]
    lines.append("")
    with open(PLAN_MD, "w") as f:
        f.write("\n".join(lines))

    done = done_sets(progress)
    st = ["| Block | Topic | Reading | Video |", "|---|---|---|---|"]
    for b in queue["blocks"]:
        r = [i for i in queue["reading"] if i["block"] == b["id"]]
        v = [x for x in queue["video"] if x["block"] == b["id"]]
        rd = minutes(i for i in r if i["id"] in done["reading"])
        vd = minutes(x for x in v if x["id"] in done["video"])
        st.append("| %s | %s | %d%% | %d%% |" % (b["id"], b["title"].split(":")[0],
                  100 * rd // max(1, minutes(r)), 100 * vd // max(1, minutes(v))))
    quizzes = [v["quiz"] for v in progress["days"].values() if v.get("quiz")]
    c = sum(q["correct"] for q in quizzes)
    t = sum(q["total"] for q in quizzes)
    days_done = sum(1 for v in progress["days"].values() if v["status"] in ("done", "partial"))
    summary = ("Study days completed: **%d**. Quiz accuracy: **%s**. Open mistakes to revisit: **%d**. "
               "Labs done: **%d of %d**. Final days: **%d of %d**. Projected end of exam week: **%s**. "
               "Exam: **%s**." % (
                   days_done, "%d/%d (%d%%)" % (c, t, 100 * c // t) if t else "no quizzes yet", open_mistakes(),
                   len(done["labs"]), len(queue["labs"]), len(done["final"]), len(queue["final_days"]),
                   last["date"].strftime("%d %b %Y") if last else "done",
                   dt.date.fromisoformat(exam).strftime("%d %b %Y") if exam else "not booked yet"))
    block = "<!-- status:start -->\n%s\n\n%s\n<!-- status:end -->" % (summary, "\n".join(st))
    if os.path.exists(README):
        text = open(README).read()
        text = re.sub(r"<!-- status:start -->.*?<!-- status:end -->", lambda m: block, text, flags=re.S)
        open(README, "w").write(text)
    return last["date"] if last else None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("today")
    t.add_argument("--date")
    t.add_argument("--replan", action="store_true")
    c = sub.add_parser("complete")
    c.add_argument("--date")
    c.add_argument("--skip", nargs="*")
    c.add_argument("--score")
    l = sub.add_parser("labs")
    l.add_argument("--done", nargs="+", required=True)
    l.add_argument("--date")
    o = sub.add_parser("off")
    o.add_argument("--date", required=True)
    o.add_argument("--to")
    o.add_argument("--undo", action="store_true")
    e = sub.add_parser("exam")
    g = e.add_mutually_exclusive_group(required=True)
    g.add_argument("--date")
    g.add_argument("--clear", action="store_true")
    sub.add_parser("refresh")
    args = p.parse_args()
    if args.cmd == "refresh":
        print("PLAN.md and README status refreshed; projected end of exam week", refresh())
    else:
        {"today": cmd_today, "complete": cmd_complete, "labs": cmd_labs, "off": cmd_off, "exam": cmd_exam}[args.cmd](args)


if __name__ == "__main__":
    main()

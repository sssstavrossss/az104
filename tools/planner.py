#!/usr/bin/env python3
"""Daily AZ-104 planner. State lives in progress.json; the study queue in syllabus/queue.json.

  python3 tools/planner.py today [--date YYYY-MM-DD] [--replan]
      Plan the day (idempotent: an existing plan is returned unchanged) and print it as JSON.
  python3 tools/planner.py complete [--date D] [--skip ID ...] [--score 4/5]
      Mark the day's items done (except --skip) and record the quiz score.
  python3 tools/planner.py labs --done LAB_01 [LAB_02a ...] [--date D]
      Record labs you finished.
  python3 tools/planner.py refresh
      Rewrite PLAN.md (forecast to the finish) and the status block in README.md.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, "syllabus", "queue.json")
PROGRESS = os.path.join(ROOT, "progress.json")
MISTAKES = os.path.join(ROOT, "review", "mistakes.md")
PLAN_MD = os.path.join(ROOT, "PLAN.md")
README = os.path.join(ROOT, "README.md")
TAIL_MINUTES = 6  # never leave a module's last few minutes for tomorrow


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


def quiz_size(d):
    return {5: 8, 6: 10}.get(d.weekday(), 5)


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


def minutes(items):
    return sum(i["minutes"] for i in items)


REVIEW_DOMAINS = ["identity", "storage", "compute", "networking", "monitoring"]


def plan_day(d, queue, done_r, done_v, settings):
    """Return (reading, video) for date d given the sets of finished item ids.
    ([], []) while a weekend-only task is pending means a domain review day."""
    blocks = [b["id"] for b in queue["blocks"]]
    review = {b["id"] for b in queue["blocks"] if b["review"]}
    bidx = {b: i for i, b in enumerate(blocks)}
    budget = settings["budgets"][day_type(d)]
    tol = settings["tolerance"]
    cap = budget["cap"]
    weekend = day_type(d) == "weekend"

    rem_r = [i for i in queue["reading"] if i["id"] not in done_r and (weekend or not i.get("weekend_only"))]
    rem_v = [v for v in queue["video"] if v["id"] not in done_v]
    learn_r = [i for i in rem_r if i["block"] not in review]
    learn_v = [v for v in rem_v if v["block"] not in review]

    if not learn_r and not learn_v:  # final review: the cram first, then exam-readiness tasks that fit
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


def plan_labs(d, queue, done_r, labs_done, settings):
    """On Saturdays at least min_gap days after the last lab session, suggest labs whose topics are covered."""
    if d.weekday() != 5:
        return []
    rules = settings["labs"]
    if labs_done:
        last = max(dt.date.fromisoformat(x) for x in labs_done.values())
        if (d - last).days < rules["min_gap_days"]:
            return []
    finished_blocks = {b["id"] for b in queue["blocks"]
                       if all(i["id"] in done_r for i in queue["reading"] if i["block"] == b["id"])}
    eligible = [l for l in queue["labs"] if l["id"] not in labs_done and l["after"] in finished_blocks]
    out, total = [], 0
    for l in eligible:
        if out and total + l["minutes"] > rules["max_minutes"]:
            break
        out.append(l)
        total += l["minutes"]
    return out if total >= rules["min_minutes"] else []


# ---------- commands ----------

def by_id(queue):
    m = {i["id"]: i for i in queue["reading"]}
    m.update({v["id"]: v for v in queue["video"]})
    m.update({l["id"]: l for l in queue["labs"]})
    return m


def done_sets(progress):
    return set(progress["done"]["reading"]), set(progress["done"]["video"]), dict(progress["done"]["labs"])


def open_mistakes():
    if not os.path.exists(MISTAKES):
        return 0
    return len(re.findall(r"^- \*\*Status:\*\* open", open(MISTAKES).read(), re.M))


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
    if args.replan:
        progress["days"].pop(key, None)
    if key not in progress["days"]:
        done_r, done_v, labs_done = done_sets(progress)
        reading, video = plan_day(d, queue, done_r, done_v, progress["settings"])
        labs = plan_labs(d, queue, done_r, labs_done, progress["settings"])
        review_domain = None
        pending = [i for i in queue["reading"] if i["id"] not in done_r]
        if not reading and not video and pending:
            n = sum(1 for v in progress["days"].values() if v.get("review_domain"))
            review_domain = REVIEW_DOMAINS[n % len(REVIEW_DOMAINS)]
        progress["days"][key] = {
            "day": (d - start).days + 1, "type": day_type(d),
            "reading": [i["id"] for i in reading], "video": [v["id"] for v in video], "labs": [l["id"] for l in labs],
            "review_domain": review_domain, "status": "planned", "quiz": None,
        }
        save(progress)
    day = progress["days"][key]
    idx = by_id(queue)
    blocks = {b["id"]: b for b in queue["blocks"]}
    reading = [idx[i] for i in day["reading"]]
    video = [idx[i] for i in day["video"]]
    earlier = [k for k in progress["days"] if k < key]
    prev = progress["days"][max(earlier)] if earlier else None
    carried = sorted({i for k in earlier for i in progress["days"][k]["reading"] + progress["days"][k]["video"]}
                     & set(day["reading"] + day["video"]))
    out = {
        "date": key, "weekday": d.strftime("%A"), "day": day["day"], "type": day["type"],
        "budget": progress["settings"]["budgets"][day["type"]], "quiz_questions": quiz_size(d),
        "weekly_review": d.weekday() == 6,
        "blocks": [blocks[b] for b in sorted({i["block"] for i in reading + video})],
        "reading": reading, "video": video, "labs": [idx[i] for i in day["labs"]],
        "minutes": {"read": sum(i["minutes"] for i in reading), "watch": sum(v["minutes"] for v in video)},
        "previous_day": {"date": max(earlier), "status": prev["status"]} if prev else None,
        "carried_over": carried, "open_mistakes": open_mistakes(), "status": day["status"],
        "review_domain": day.get("review_domain"),
        "finished": not reading and not video and not day.get("review_domain"),
    }
    print(json.dumps(out, indent=1))


def cmd_complete(args):
    queue, progress = load()
    key = parse_date(args.date).isoformat()
    day = progress["days"].get(key)
    if not day:
        raise SystemExit("No plan for %s; run `today` first." % key)
    skip = set(args.skip or [])
    unknown = skip - set(day["reading"] + day["video"])
    if unknown:
        raise SystemExit("Not in today's plan: %s" % sorted(unknown))
    for kind, field in (("reading", "reading"), ("video", "video")):
        have = set(progress["done"][kind])
        progress["done"][kind] += [i for i in day[field] if i not in skip and i not in have]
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


def forecast(queue, progress):
    done_r, done_v, labs_done = done_sets(progress)
    labs_done = dict(labs_done)
    start = dt.date.fromisoformat(progress["start_date"])
    today = dt.date.today()
    planned = [k for k, v in progress["days"].items() if v["status"] == "planned"]
    d = max(start, today)
    rows = []
    idx = by_id(queue)
    # an open plan for today counts as the first forecast row
    for k in sorted(planned):
        if k >= d.isoformat():
            v = progress["days"][k]
            rows.append((dt.date.fromisoformat(k), [idx[i] for i in v["reading"]], [idx[i] for i in v["video"]], [idx[i] for i in v["labs"]], v.get("review_domain")))
            done_r |= set(v["reading"])
            done_v |= set(v["video"])
            for l in v["labs"]:
                labs_done[l] = k
            d = dt.date.fromisoformat(k) + dt.timedelta(days=1)
    reviews = sum(1 for v in progress["days"].values() if v.get("review_domain"))
    all_r = {i["id"] for i in queue["reading"]}
    all_v = {v["id"] for v in queue["video"]}
    for _ in range(400):
        material_left = bool(all_r - done_r or all_v - done_v)
        labs_left = any(l["id"] not in labs_done for l in queue["labs"])
        if not material_left and not labs_left:
            break
        reading, video = plan_day(d, queue, done_r, done_v, progress["settings"])
        labs = plan_labs(d, queue, done_r, labs_done, progress["settings"])
        domain = None
        if material_left and not reading and not video:
            domain = REVIEW_DOMAINS[reviews % len(REVIEW_DOMAINS)]
            reviews += 1
        if material_left or labs:
            rows.append((d, reading, video, labs, domain))
        done_r |= {i["id"] for i in reading}
        done_v |= {v["id"] for v in video}
        for l in labs:
            labs_done[l["id"]] = d.isoformat()
        d += dt.timedelta(days=1)
    return rows


def refresh(queue=None, progress=None):
    if queue is None:
        queue, progress = load()
    rows = forecast(queue, progress)
    start = dt.date.fromisoformat(progress["start_date"])
    blocks = {b["id"]: b for b in queue["blocks"]}
    finish = rows[-1][0] if rows else None
    lines = ["# Study plan forecast", "",
             "Generated by `tools/planner.py` on %s. It assumes every remaining day gets done; the planner carries "
             "skipped work forward, so the dates shift when life happens. Only today's row is final: each morning's "
             "curriculum is planned that day." % dt.date.today().isoformat(), ""]
    if finish:
        lines += ["**Projected finish of the material:** %s (Day %d). Book the exam for a few days after that." %
                  (finish.strftime("%a %d %b %Y"), (finish - start).days + 1), ""]
    lines += ["| Day | Date | Block | Read | Watch | Lab (extra) |", "|---|---|---|---|---|---|"]
    for d, reading, video, labs, domain in rows:
        bl = sorted({i["block"] for i in reading + video})
        read = summarize_reading(reading) or ("Domain review: %s (cheat notes and open mistakes)" % domain if domain else "-")
        lines.append("| %d | %s | %s | %s (%d min) | %s (%d min) | %s |" % (
            (d - start).days + 1, d.strftime("%a %d %b"), ", ".join(bl) or "review",
            read, sum(i["minutes"] for i in reading) or (40 if domain else 0),
            summarize_video(video) or "-", sum(v["minutes"] for v in video),
            ", ".join("%s (%d min)" % (l["id"], l["minutes"]) for l in labs)))
    lines.append("")
    with open(PLAN_MD, "w") as f:
        f.write("\n".join(lines))

    done_r, done_v, labs_done = done_sets(progress)
    st = ["| Block | Topic | Reading | Video |", "|---|---|---|---|"]
    for b in queue["blocks"]:
        r = [i for i in queue["reading"] if i["block"] == b["id"]]
        v = [x for x in queue["video"] if x["block"] == b["id"]]
        rd = sum(i["minutes"] for i in r if i["id"] in done_r)
        vd = sum(x["minutes"] for x in v if x["id"] in done_v)
        st.append("| %s | %s | %d%% | %d%% |" % (b["id"], b["title"].split(":")[0],
                  100 * rd // max(1, sum(i["minutes"] for i in r)), 100 * vd // max(1, sum(x["minutes"] for x in v))))
    quizzes = [v["quiz"] for v in progress["days"].values() if v.get("quiz")]
    c = sum(q["correct"] for q in quizzes)
    t = sum(q["total"] for q in quizzes)
    days_done = sum(1 for v in progress["days"].values() if v["status"] in ("done", "partial"))
    summary = ("Study days completed: **%d**. Quiz accuracy: **%s**. Open mistakes to revisit: **%d**. "
               "Labs done: **%d of %d**. Projected finish: **%s**." % (
                   days_done, "%d/%d (%d%%)" % (c, t, 100 * c // t) if t else "no quizzes yet", open_mistakes(),
                   len(labs_done), len(queue["labs"]), finish.strftime("%d %b %Y") if finish else "done"))
    block = "<!-- status:start -->\n%s\n\n%s\n<!-- status:end -->" % (summary, "\n".join(st))
    if os.path.exists(README):
        text = open(README).read()
        text = re.sub(r"<!-- status:start -->.*?<!-- status:end -->", lambda m: block, text, flags=re.S)
        open(README, "w").write(text)
    return finish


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
    sub.add_parser("refresh")
    args = p.parse_args()
    if args.cmd == "today":
        cmd_today(args)
    elif args.cmd == "complete":
        cmd_complete(args)
    elif args.cmd == "labs":
        cmd_labs(args)
    else:
        f = refresh()
        print("PLAN.md and README status refreshed; projected finish", f)


if __name__ == "__main__":
    main()

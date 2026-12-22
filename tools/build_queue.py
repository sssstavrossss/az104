#!/usr/bin/env python3
"""Build the ordered AZ-104 study queue from syllabus/sources.json.

Reads the Microsoft Learn catalog API, module pages, docs pages (as Markdown),
John Savill's YouTube chapter lists, and the official lab files, then writes:

  syllabus/queue.json      ordered reading items, video segments, labs
  syllabus/syllabus.md     the same, for humans
  syllabus/exam-skills.md  the official "skills measured" outline
  syllabus/videos.json     cache of video chapters (used if YouTube fails)

Rerun it to pick up changes Microsoft makes to the modules:
  python3 tools/build_queue.py
"""
import concurrent.futures as cf
import datetime as dt
import json
import math
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYL = os.path.join(ROOT, "syllabus")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
LABS_RAW = "https://raw.githubusercontent.com/MicrosoftLearning/AZ-104-MicrosoftAzureAdministrator/master/Instructions/Labs/"
LABS_SITE = "https://microsoftlearning.github.io/AZ-104-MicrosoftAzureAdministrator/Instructions/Labs/"
LAB_TIME_FACTOR = 1.5  # Microsoft's lab estimates assume you already know the portal.
MAX_CHAPTER_MIN = 20   # longer chapters are split into parts of at most ~15 minutes


def fetch(url, accept=None, cookies=None):
    headers = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}
    if accept:
        headers["Accept"] = accept
    if cookies:
        headers["Cookie"] = cookies
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8"), r.geturl()


def strip_query(url):
    return url.split("?")[0]


# ---------- Microsoft Learn modules ----------

def classify_unit(title, minutes):
    t = title.lower()
    if re.search(r"exercise|try-this|challenge|^solution$|simulation|validate success|clean up", t):
        return "skim", min(minutes, 3)
    if re.search(r"assessment|knowledge check|check your knowledge", t):
        return "check", min(minutes, 5)
    if t.startswith("summary"):
        return "summary", min(minutes, 2)
    if t == "introduction":
        return "intro", min(minutes, 3)
    return "read", minutes


def module_unit_urls(module_url):
    html, _ = fetch(module_url)
    hrefs = re.findall(r'href="(\d+)-([a-z0-9-]+)/?"', html)
    seen = {}
    for n, slug in hrefs:
        seen.setdefault(int(n), slug)
    return [module_url + "%d-%s" % (n, seen[n]) for n in sorted(seen)]


def build_module(uid, catalog):
    mod = catalog["modules"].get(uid)
    if not mod:
        raise SystemExit("Module not in catalog: " + uid)
    murl = strip_query(mod["url"])
    urls = module_unit_urls(murl)
    if len(urls) != len(mod["units"]):
        raise SystemExit("Unit count mismatch for %s: page %d vs catalog %d" % (uid, len(urls), len(mod["units"])))
    items = []
    for i, uuid in enumerate(mod["units"]):
        u = catalog["units"][uuid]
        kind, minutes = classify_unit(u["title"], u["duration_in_minutes"])
        items.append({
            "id": uuid, "kind": kind, "title": u["title"], "minutes": minutes,
            "source_minutes": u["duration_in_minutes"], "url": urls[i],
            "module": mod["title"], "module_url": murl, "module_uid": uid,
        })
    return items


# ---------- docs pages and tasks ----------

def build_doc(entry):
    md, final = fetch(entry["doc"], accept="text/markdown")
    m = re.search(r"^canonicalUrl:\s*(\S+)", md, re.M)
    url = m.group(1) if m else strip_query(final)
    body = re.sub(r"^---.*?---", "", md, count=1, flags=re.S)
    body = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", body)
    body = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body)
    words = len(re.findall(r"[A-Za-z0-9][\w'-]*", body))
    raw = words / 200.0
    minutes = max(3, min(15, int(round(raw))))
    return [{
        "id": "doc:" + url.replace("https://learn.microsoft.com/en-us/", ""),
        "kind": "doc", "title": entry["title"], "minutes": minutes,
        "source_minutes": int(round(raw)), "url": url, "module": "Microsoft Learn docs",
        "skim_note": "Long page: read the overview and the sections on exam objectives." if raw > 15 else None,
    }]


def build_task(entry):
    slug = re.sub(r"[^a-z0-9]+", "-", entry["title"].lower()).strip("-")[:40]
    return [{
        "id": "task:" + slug, "kind": "task", "title": entry["title"],
        "minutes": entry["minutes"], "source_minutes": entry["minutes"], "url": entry["task"],
        "module": "Exam readiness",
    }]


# ---------- YouTube chapters ----------

def secs(s):
    total = 0
    for x in s.split(":"):
        total = total * 60 + int(x)
    return total


def fetch_video(vid):
    html, _ = fetch("https://www.youtube.com/watch?v=" + vid, cookies="SOCS=CAI; CONSENT=YES+1")
    desc = json.loads('"' + re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', html).group(1) + '"')
    length = int(re.search(r'"lengthSeconds":"(\d+)"', html).group(1))
    marks = []
    for line in desc.splitlines():
        m = re.match(r"\s*\(?((?:\d+:)?\d{1,2}:\d{2})\)?\s*[-\u2013:]?\s*(.+)", line)
        if m:
            marks.append((secs(m.group(1)), m.group(2).strip()))
    chapters = []
    for i, (start, title) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else length
        chapters.append({"start": start, "end": end, "title": title})
    return {"seconds": length, "chapters": chapters}


def load_videos(ids):
    cache_path = os.path.join(SYL, "videos.json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) else {}
    out = {}
    with cf.ThreadPoolExecutor(6) as ex:
        futs = {ex.submit(fetch_video, v): v for v in ids}
        for f in cf.as_completed(futs):
            v = futs[f]
            try:
                out[v] = f.result()
            except Exception as e:  # YouTube is flaky for scripts; fall back to the cache
                if v not in cache:
                    raise SystemExit("Could not read chapters for %s (%s) and no cache" % (v, e))
                print("warning: using cached chapters for", v, "-", e, file=sys.stderr)
                out[v] = cache[v]
    json.dump(out, open(cache_path, "w"), indent=1, sort_keys=True)
    return out


def chapter_index(chapters, title, vid):
    for i, c in enumerate(chapters):
        if c["title"] == title:
            return i
    raise SystemExit("Chapter %r not found in video %s" % (title, vid))


def build_watch(entry, block, videos, names):
    vid = entry["video"]
    block_id = block["id"]
    suffix = "#review" if block.get("review") else ""  # the final review rewatches the cram
    chs = videos[vid]["chapters"]
    if entry.get("whole"):  # a video without chapters: cut it into ~12 minute parts
        n = max(1, int(round(videos[vid]["seconds"] / 720.0)))
        step = videos[vid]["seconds"] / float(n)
        chs = [{"start": int(k * step), "end": int((k + 1) * step) if k + 1 < n else videos[vid]["seconds"],
                "title": "Part %d of %d" % (k + 1, n)} for k in range(n)]
        entry = {"from": chs[0]["title"], "to": None}
    a = chapter_index(chs, entry["from"], vid)
    b = chapter_index(chs, entry["to"], vid) if entry.get("to") else len(chs)
    # merge sub-minute chapters into the next one so every segment is watchable
    picked = []
    for c in chs[a:b]:
        if picked and picked[-1]["end"] - picked[-1]["start"] < 60:
            picked[-1] = {"start": picked[-1]["start"], "end": c["end"], "title": picked[-1]["title"] + " / " + c["title"]}
        else:
            picked.append(dict(c))
    items = []
    for c in picked:
        length = c["end"] - c["start"]
        parts = max(1, int(math.ceil(length / 60.0 / 15))) if length > MAX_CHAPTER_MIN * 60 else 1
        step = length / parts
        for p in range(parts):
            s = int(c["start"] + p * step)
            e = int(c["start"] + (p + 1) * step) if p + 1 < parts else c["end"]
            title = c["title"] + (" (part %d of %d)" % (p + 1, parts) if parts > 1 else "")
            items.append({
                "id": "yt:%s@%d%s" % (vid, s, suffix), "block": block_id, "video": vid, "video_title": names[vid],
                "chapter": title, "start": s, "end": e, "minutes": max(1, int(round((e - s) / 60.0))),
                "url": "https://www.youtube.com/watch?v=%s&t=%ds" % (vid, s),
            })
    return items


# ---------- labs ----------

def build_lab(entry):
    md, _ = fetch(LABS_RAW + entry["file"] + ".md")
    title = re.search(r"^# (.+)$", md, re.M).group(1).strip()
    m = re.search(r"duration:\s*(\d+)", md) or re.search(r"Estimated tim\w*:\s*(\d+)", md, re.I)
    est = int(m.group(1)) if m else 45
    return {
        "id": entry["id"], "title": title, "after": entry["after"], "estimate_minutes": est,
        "minutes": int(round(est * LAB_TIME_FACTOR / 5.0) * 5),
        "url": LABS_SITE + entry["file"] + ".html",
        "source": "https://github.com/MicrosoftLearning/AZ-104-MicrosoftAzureAdministrator/blob/master/Instructions/Labs/" + entry["file"] + ".md",
    }


# ---------- study guide ----------

def build_exam_skills(url):
    md, _ = fetch(url, accept="text/markdown")
    start = re.search(r"^## Skills measured as of .*$", md, re.M)
    end = re.search(r"^## Study resources", md, re.M)
    section = md[start.start():end.start()] if start and end else md
    updated = re.search(r"^updated_at:\s*(\S+)", md, re.M)
    head = ("# AZ-104 skills measured\n\nSource: [official study guide](%s)%s. "
            "Regenerated by `tools/build_queue.py`.\n\n" % (url, ", page updated " + updated.group(1)[:10] if updated else ""))
    return head + section.replace("\n## ", "\n## ").strip() + "\n"


# ---------- main ----------

def main():
    src = json.load(open(os.path.join(SYL, "sources.json")))
    print("fetching Microsoft Learn catalog ...", file=sys.stderr)
    cat_raw = json.loads(fetch("https://learn.microsoft.com/api/catalog/?locale=en-us&type=modules,units")[0])
    catalog = {"modules": {m["uid"]: m for m in cat_raw["modules"]}, "units": {u["uid"]: u for u in cat_raw["units"]}}

    jobs = []
    for b in src["blocks"]:
        for e in b["read"]:
            jobs.append((b["id"], e))

    def run(job):
        bid, e = job
        if "module" in e:
            return build_module(e["module"], catalog)
        if "doc" in e:
            return build_doc(e)
        return build_task(e)

    print("fetching %d modules/docs ..." % len(jobs), file=sys.stderr)
    with cf.ThreadPoolExecutor(8) as ex:
        results = list(ex.map(run, jobs))
    reading = []
    for (bid, _), items in zip(jobs, results):
        for it in items:
            it["block"] = bid
            reading.append(it)

    ids = sorted({w["video"] for b in src["blocks"] for w in b["watch"]})
    print("fetching %d videos ..." % len(ids), file=sys.stderr)
    videos = load_videos(ids)
    video = []
    for b in src["blocks"]:
        for w in b["watch"]:
            video.extend(build_watch(w, b, videos, src["videos"]))

    print("fetching labs and study guide ...", file=sys.stderr)
    with cf.ThreadPoolExecutor(8) as ex:
        labs = list(ex.map(build_lab, src["labs"]))
    skills = build_exam_skills(src["exam"]["study_guide"])

    for kind, items in (("reading", reading), ("video", video)):
        dup = [i["id"] for i in items if [j["id"] for j in items].count(i["id"]) > 1]
        if dup:
            raise SystemExit("duplicate %s ids: %s" % (kind, sorted(set(dup))))

    blocks = [{"id": b["id"], "title": b["title"], "domain": b["domain"], "review": bool(b.get("review"))}
              for b in src["blocks"]]
    queue = {"generated": dt.date.today().isoformat(), "exam": src["exam"], "blocks": blocks,
             "reading": reading, "video": video, "labs": labs, "final_days": src["final_days"]}
    json.dump(queue, open(os.path.join(SYL, "queue.json"), "w"), indent=1)
    open(os.path.join(SYL, "exam-skills.md"), "w").write(skills)
    open(os.path.join(SYL, "syllabus.md"), "w").write(render_syllabus(queue))
    tr = sum(i["minutes"] for i in reading)
    tv = sum(i["minutes"] for i in video)
    tl = sum(l["minutes"] for l in labs)
    print("reading %d items %d min | video %d segments %d min | labs %d, %d min" % (len(reading), tr, len(video), tv, len(labs), tl))


def fmt_ts(s):
    h, rem = divmod(int(s), 3600)
    m, sec = divmod(rem, 60)
    return "%d:%02d:%02d" % (h, m, sec) if h else "%d:%02d" % (m, sec)


def render_syllabus(q):
    out = ["# AZ-104 syllabus", "",
           "Generated by `tools/build_queue.py` on %s from the official Microsoft Learn AZ-104 learning paths, "
           "extra official modules and docs for exam objectives the paths skip, and chosen chapters from John Savill's "
           "Technical Training. Minutes are study minutes: exercise units count as a 3-minute skim, because you do the "
           "hands-on work in the labs." % q["generated"], ""]
    out.append("| Block | Topic | Reading | Video |")
    out.append("|---|---|---|---|")
    for b in q["blocks"]:
        r = sum(i["minutes"] for i in q["reading"] if i["block"] == b["id"])
        v = sum(i["minutes"] for i in q["video"] if i["block"] == b["id"])
        out.append("| %s | %s | %d min | %d min |" % (b["id"], b["title"], r, v))
    out.append("")
    for b in q["blocks"]:
        out.append("## %s. %s" % (b["id"], b["title"]))
        out.append("")
        out.append("**Read**")
        out.append("")
        last = None
        for i in [x for x in q["reading"] if x["block"] == b["id"]]:
            if i.get("module_url") and i["module"] != last:
                out.append("- Module: [%s](%s)" % (i["module"], i["module_url"]))
                last = i["module"]
            if i.get("module_url"):
                out.append("  - [%s](%s) (%d min%s)" % (i["title"], i["url"], i["minutes"], ", skim" if i["kind"] == "skim" else ""))
            else:
                last = None
                out.append("- %s: [%s](%s) (%d min)" % ("Docs" if i["kind"] == "doc" else "Task", i["title"], i["url"], i["minutes"]))
        out.append("")
        out.append("**Watch**")
        out.append("")
        for v in [x for x in q["video"] if x["block"] == b["id"]]:
            out.append("- [%s](%s) %s to %s: %s (%d min)" % (v["video_title"], v["url"], fmt_ts(v["start"]), fmt_ts(v["end"]), v["chapter"], v["minutes"]))
        out.append("")
    out.append("## Labs (extra, on lab weekends)")
    out.append("")
    out.append("Official Microsoft labs. Times are Microsoft's estimate x1.5, rounded.")
    out.append("")
    for l in q["labs"]:
        out.append("- [%s](%s): about %d min, after %s" % (l["title"], l["url"], l["minutes"], l["after"]))
    out.append("")
    out.append("## Final stretch")
    out.append("")
    out.append("The days after the material, in this order: five domain reviews, the official practice assessment, "
               "then exam week. Weekend days go on a weekend where possible.")
    out.append("")
    for t in q["final_days"]:
        link = " [%s](%s)." % (t["url"], t["url"]) if t.get("url") else ""
        out.append("- **%s** (%s, about %d min%s): %s%s" % (t["title"], t["stage"], t["minutes"], ", weekend" if t.get("weekend") else "", t["detail"], link))
    out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    main()

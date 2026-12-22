#!/usr/bin/env python3
"""Print Microsoft Learn pages (training units or docs) as Markdown, to ground notes and quizzes.

  python3 tools/learn_text.py URL [URL ...]
  python3 tools/learn_text.py --date 2026-12-31     # every reading item planned for that day
"""
import concurrent.futures as cf
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def fetch(url):
    req = urllib.request.Request(url, headers={"Accept": "text/markdown", "User-Agent": "az104-study-notes"})
    with urllib.request.urlopen(req, timeout=60) as r:
        md = r.read().decode("utf-8")
    md = re.sub(r"^---.*?---\s*", "", md, count=1, flags=re.S)
    md = re.sub(r"!\[[^\]]*\]\([^)]*\)\s*", "", md)           # images
    md = re.sub(r"^(Completed|- \d+ minutes?)\s*$", "", md, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", md).strip()


def urls_for_day(date):
    progress = json.load(open(os.path.join(ROOT, "progress.json")))
    queue = json.load(open(os.path.join(ROOT, "syllabus", "queue.json")))
    idx = {i["id"]: i for i in queue["reading"]}
    day = progress["days"].get(date)
    if not day:
        raise SystemExit("No plan for %s; run tools/planner.py today first." % date)
    return [idx[i]["url"] for i in day["reading"] if idx[i]["kind"] != "task"]


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    urls = urls_for_day(args[1]) if args[0] == "--date" else args
    with cf.ThreadPoolExecutor(8) as ex:
        pages = list(ex.map(lambda u: (u, fetch(u)), urls))
    for url, md in pages:
        print("\n===== %s =====\n%s\n" % (url, md))


if __name__ == "__main__":
    main()

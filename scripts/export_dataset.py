"""Build dataset/: HN Hindsight's results as plain CSV and JSON, without Hacker News text or per-person rows.

    uv run python scripts/export_dataset.py

Needs the local data/ and runs/ folders (git-ignored). No model call.

Content rules (CLAUDE.md) are applied twice:
1. Each model-written field is filtered as its table is built, the same way the site's data is:
   politics is count-only, and a row whose text contains the HN handle of an author it cites is dropped.
2. A final scan re-checks every text cell of every file: no political terms (except the label of the
   count-only C1 bucket in topic_mix/), and none of the handles behind any comment the dataset cites.
   If that scan finds anything, the script deletes what it wrote and stops.
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pyarrow.parquet as pq

from hns import ablation, ablation_l2, ablation_l3
from hns.config import DATA, ROOT, RUNS
from hns.guards import is_political
from hns.l1_report import _lookup, entity_words, user_hits
from hns.pack import _con, _src, source_files
from hns.passes.labels import MIN_COMMENTS, SAMPLE_MOD
from hns.passes.longctx import OUT as LC_OUT
from hns.schemas.p1 import BUCKETS
from hns.topicmix import load_labels

NAME = "v1_ge200_run1"
CATALOG = RUNS / "judge" / "v1_curated.json"
OUT = ROOT / "dataset"
SITE_DATA = ROOT / "site" / "data"
ABL = RUNS / "ablation" / NAME
HN = "https://news.ycombinator.com/item?id="
KEEP = {"README.md", "LICENSE"}  # hand-written; everything else in dataset/ is regenerated

WRITTEN: dict[str, int] = {}  # path inside dataset/ -> rows
TEXT_OK_POLITICAL = {("topic_mix/by_month.csv", "bucket_label"), ("topic_mix/by_year.csv", "bucket_label"),
                     ("topic_mix/buckets.csv", "label")}
# Ordinary technical words that are also the handle of some author cited elsewhere in the dataset (none is cited
# by the row it appears in). Checked by hand, Dec 14 2026.
REVIEWED_WORDS = {"rsync", "prefork", "opencl", "watson", "networked", "contingencies", "continuations", "100k"}


def jl(p: Path):
    return json.loads(p.read_text())


def ym(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m") if ts else None


def ids(xs) -> str:
    return " ".join(str(x) for x in xs)


def cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    return v


def write_csv(rel: str, cols: list[str], rows: list[dict]) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([cell(r.get(c)) for c in cols])
    WRITTEN[rel] = len(rows)


def write_json(rel: str, obj) -> None:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    WRITTEN[rel] = len(obj) if isinstance(obj, list) else 1


# ---------------------------------------------------------------------------------------------- load everything
cat = jl(CATALOG)
SAFE = entity_words(cat)
SUBJECT_NAME = {s["subject_id"]: s["name"] for s in cat["subjects"]}

l1_rows = pq.read_table(LC_OUT / NAME / "L1_predictions.parquet").to_pylist()  # filtered by l1_report
l1_consensus = jl(LC_OUT / NAME / "L1_consensus.json")  # filtered by l1_report
l1_audit = jl(LC_OUT / NAME / "L1_audit.json")
main = {t: {f.stem: jl(f) for f in sorted((LC_OUT / NAME / t).glob("*.json"))} for t in ("L1", "L2", "L3")}

abl1_subjects = ablation.ABL_SUBJECTS.split(",")
abl2_subjects = ablation_l2.L2_SUBJECTS.split(",")
abl3_subjects = ablation_l3.L3_SUBJECTS.split(",") + ablation_l3.BIG_SUBJECTS.split(",")
abl1 = {s: ablation._arm_rows(NAME, s) for s in abl1_subjects}
abl2 = {s: ablation_l2._arms(NAME, s) for s in abl2_subjects}
abl3 = {}
for s in abl3_subjects:
    for arm in ("C", "C2", "A", "S", "S2", "R"):
        p = ablation_l3._arm_path(NAME, arm, s)
        if p.exists():
            abl3[(arm, s)] = jl(p)["rows"]

newtech = jl(SITE_DATA / "newtech.json")
discover = jl(SITE_DATA / "newtech_discover.json")
launches = jl(SITE_DATA / "launches.json")
aipulse = jl(SITE_DATA / "aipulse.json")
journeys = jl(SITE_DATA / "l4.json")

cited: set[int] = set()
for r in l1_rows:
    cited |= {r["cid"], *r["evidence"], *r["retros"]}
cited |= {i["cid"] for i in l1_audit["items"]}
for t in ("L1", "L2", "L3"):
    for d in main[t].values():
        for r in d["rows"]:
            cited |= {*([r["cid"]] if "cid" in r else []), *r.get("evidence", []), *r.get("retros", []), *r.get("trigger", [])}
for arms in list(abl1.values()) + list(abl2.values()):
    for rows in arms.values():
        for r in rows or []:
            cited |= {*([r["cid"]] if "cid" in r else []), *r.get("evidence", []), *r.get("retros", [])}
for rows in abl3.values():
    for r in rows:
        cited |= {*r.get("evidence", []), *r.get("trigger", [])}
for s in newtech["subjects"]:
    for r in s["rows"]:
        cited |= {x for x, _ in r["ev"]}
cited |= {x for r in discover["new"] for x, _ in r["ev"]}
cited |= {r["id"] for r in launches}
cited |= {r["cid"] for r in jl(ABL / "D_audit.json")["items"]}

print(f"looking up {len(cited):,} cited items...", file=sys.stderr)
TIMES, BY, _ = _lookup(cited)
DROPPED: Counter = Counter()


def ok(section: str, texts: list[str], cites) -> bool:
    """The site's rule for model-written rows: no political terms, no handle of an author the row cites."""
    if is_political(*texts):
        DROPPED[(section, "political")] += 1
        return False
    handles = {BY[x] for x in cites if x in BY}
    if any(user_hits(t, handles, SAFE) for t in texts if t):
        DROPPED[(section, "username")] += 1
        return False
    return True


if OUT.exists():
    for p in OUT.iterdir():  # keep nothing stale except the hand-written README.md and LICENSE (the README file table is regenerated below)
        if p.name not in KEEP:
            shutil.rmtree(p) if p.is_dir() else p.unlink()

# ---------------------------------------------------------------------------------------------- catalog
write_csv("catalog/subjects.csv", ["subject_id", "name", "tasks", "entity_ids", "why"],
          [{"subject_id": s["subject_id"], "name": s["name"], "tasks": " ".join(s["tasks"]),
            "entity_ids": " ".join(s["entity_ids"]), "why": s.get("why")}
           for s in cat["subjects"] if ok("catalog", [s["name"], s.get("why", "")], [])])
write_csv("catalog/entities.csv", ["entity_id", "name", "kind", "aliases"],
          [{"entity_id": e["id"], "name": e["name"], "kind": e["kind"], "aliases": " | ".join(e.get("aliases", []))}
           for e in cat["entities"] if ok("catalog", [e["name"], *e.get("aliases", [])], [])])
write_csv("catalog/eras.csv", ["name", "start", "end", "description"],
          [e for e in cat["eras"] if ok("catalog", [e["name"], e["description"]], [])])
# The same catalog in the form `hns lc mentions|build|run` reads, matching rules included, so a clone can rerun
# our subjects or add its own (see "Run it on your own subject" in the main README).
write_json("catalog/catalog.json", {
    "about": "HN Hindsight subject catalog for `uv run hns lc mentions|build|run dataset/catalog/catalog.json`. "
             "Entities are matched by aliases (case-insensitive), case_sensitive_aliases and exclude_phrases.",
    "subjects": [{k: s.get(k) for k in ("subject_id", "name", "entity_ids", "tasks", "sub_questions", "why")}
                 for s in cat["subjects"]
                 if ok("catalog_json", [s["name"], s.get("why", ""), *s.get("sub_questions", [])], [])],
    "entities": [{k: e.get(k) for k in ("id", "name", "kind", "disambiguation", "aliases", "case_sensitive_aliases",
                                        "exclude_phrases")}
                 for e in cat["entities"]
                 if ok("catalog_json", [e["name"], e.get("disambiguation", ""), *e.get("aliases", []),
                                        *e.get("case_sensitive_aliases", []), *e.get("exclude_phrases", [])], [])],
})

# ---------------------------------------------------------------------------------------------- L1
write_csv("predictions/predictions.csv",
          ["subject", "comment_id", "url", "posted", "era", "verdict", "verdict_model", "claim", "evidence_ids",
           "evidence_months", "retrospective_ids", "gap_days", "evidence_is_titles_only"],
          [{"subject": r["subject"], "comment_id": r["cid"], "url": HN + str(r["cid"]), "posted": ym(r["time"]), "era": r["era"],
            "verdict": r["verdict"], "verdict_model": r["verdict_model"], "claim": r["claim"], "evidence_ids": ids(r["evidence"]),
            "evidence_months": " ".join(ym(t) for t in r["ev_times"]), "retrospective_ids": ids(r["retros"]),
            "gap_days": r["gap_days"], "evidence_is_titles_only": r["title_only"]}
           for r in sorted(l1_rows, key=lambda r: (r["subject"], r["time"]))])
write_csv("predictions/consensus.csv", ["subject", "consensus"],
          [{"subject": k, "consensus": v} for k, v in sorted(l1_consensus.items())])
write_csv("predictions/hand_audit.csv", ["subject", "comment_id", "verdict", "audit"],
          [{"subject": i["subject"], "comment_id": i["cid"], "verdict": i["verdict"], "audit": i["audit"]}
           for i in l1_audit["items"]])

# ---------------------------------------------------------------------------------------------- L2
issues = []
for sid, d in sorted(main["L2"].items()):
    longest = next((r["longest"] for r in d["rows"] if "longest" in r), [])
    for r in d["rows"]:
        if "issue" in r and ok("L2", [r["issue"], r["desc"]], r["evidence"]):
            issues.append({"subject": sid, "issue": r["issue"], "description": r["desc"], "first_seen": r["first"],
                           "last_seen": r["last"], "status": r["status"], "among_longest": r["issue"] in longest,
                           "evidence_ids": ids(x for x in r["evidence"] if x in TIMES)})
write_csv("never_fixed/issues.csv", ["subject", "issue", "description", "first_seen", "last_seen", "status",
                                     "among_longest", "evidence_ids"], issues)

# ---------------------------------------------------------------------------------------------- L3
phases, flips = [], []
for sid, d in sorted(main["L3"].items()):
    for r in d["rows"]:
        if "phase" in r and ok("L3", [r["view"]], r["evidence"]):
            phases.append({"subject": sid, "start": r["start"], "end": r["end"], "stance": r["stance"], "view": r["view"],
                           "evidence_ids": ids(x for x in r["evidence"] if x in TIMES)})
        elif "flip" in r and ok("L3", [r["what"]], r["trigger"]):
            flips.append({"subject": sid, "month": r["when"], "change": r["change"], "what": r["what"],
                          "trigger_ids": ids(x for x in r["trigger"] if x in TIMES)})
write_csv("changed_its_mind/phases.csv", ["subject", "start", "end", "stance", "view", "evidence_ids"], phases)
write_csv("changed_its_mind/flips.csv", ["subject", "month", "change", "what", "trigger_ids"], flips)

# ---------------------------------------------------------------------------------------------- AI Pulse (aggregates, k >= 20)
REN = {"t": "period", "p": "provider", "st": "status", "src": "from", "dst": "to", "pol": "polarity"}
for key in ("monthly", "weekly", "quarterly", "shares", "multi", "flows", "flows_by_year", "churn", "lock", "reasons", "conversion"):
    rows = aipulse[key]
    cols = list(rows[0].keys())
    write_csv(f"ai_pulse/{key}.csv", [REN.get(c, c) for c in cols], [{REN.get(c, c): r[c] for c in cols} for r in rows])
write_json("ai_pulse/summary.json", {k: aipulse[k] for k in ("k_min", "names", "providers", "totals", "switch_totals", "conversion_all")})
write_json("ai_pulse/journeys_summary.json", journeys)
write_csv("ai_pulse/launches.csv", ["date", "provider", "kind", "hn_id", "what"],
          [{"date": r["date"], "provider": r["p"], "kind": r["kind"], "hn_id": r["id"], "what": r["what"]}
           for r in launches if ok("launches", [r["what"]], [r["id"]])])

# ---------------------------------------------------------------------------------------------- New to the model
expl, launch_rows, closed = [], [], []
for s in newtech["subjects"]:
    d, u = s["dossier"], s["usage"]
    launch_rows.append({"launch": s["id"], "name": s["name"], "family": s["family"], "asked_about": s["ask"],
                        "hn_items_read": d.get("items"), "threads": d.get("threads"), "input_tokens": u.get("prompt_tokens"),
                        "ids_cited": s["cited"], "ids_not_in_input": s["bad_ids"]})
    closed.append({"launch": s["id"], "closed_book_answer": s["closed"]["answer"], "verdict": s["closed"]["verdict"],
                   "note": s["closed"].get("note")})
    for n, r in enumerate(s["rows"]):
        ev = [x for x, _ in r["ev"]]
        if ok("newtech", r["f"], ev):
            expl.append({"launch": s["id"], "n": n, "section": r["k"], "text": " | ".join(r["f"]), "hand_check": r.get("check"),
                         "evidence_ids": ids(ev)})
write_csv("new_to_the_model/launches.csv", ["launch", "name", "family", "asked_about", "hn_items_read", "threads",
                                             "input_tokens", "ids_cited", "ids_not_in_input"], launch_rows)
write_csv("new_to_the_model/explainers.csv", ["launch", "n", "section", "text", "hand_check", "evidence_ids"], expl)
write_csv("new_to_the_model/closed_book.csv", ["launch", "closed_book_answer", "verdict", "note"], closed)
write_json("new_to_the_model/closed_book_discovered.json", newtech["closed_book"])
write_csv("new_to_the_model/discovered.csv", ["name", "kind", "group", "what", "evidence_ids", "found_by_keywords"],
          [{"name": r["name"], "kind": r["kind"], "group": r["group"], "what": r["what"], "evidence_ids": ids(x for x, _ in r["ev"]),
            "found_by_keywords": r["kw"]} for r in discover["new"] if ok("discover", [r["name"], r["what"]], [x for x, _ in r["ev"]])])
write_csv("new_to_the_model/discovered_groups.csv", ["group", "why"],
          [g for g in discover["groups"] if ok("discover", [g["group"], g["why"]], [])])

# ---------------------------------------------------------------------------------------------- topic mix (counts only)
for period in ("month", "year"):
    t = pq.read_table(DATA / "topicmix" / f"by_{period}.parquet").to_pylist()
    write_csv(f"topic_mix/by_{period}.csv", [period, "bucket", "bucket_label", "group", "submissions_est", "comments", "points", "labeled"],
              [{**r, "bucket_label": BUCKETS.get(r["bucket"]), "group": r["grp"],
                "submissions_est": int(r["submissions_est"]), "comments": int(r["comments"] or 0), "points": int(r["points"] or 0)}
               for r in t])
write_csv("topic_mix/buckets.csv", ["bucket", "group", "label"], [{"bucket": k, "group": k[0], "label": v} for k, v in BUCKETS.items()])
# One row per labeled story: id, month and topic code, no text. Same join as hns.topicmix, so the per-period
# `labeled` counts above are exactly these rows grouped.
con = _con()
con.register("lab", load_labels())
story_rows = [{"id": i, "month": m, "bucket": b, "weight": w} for i, m, b, w in con.execute(f"""
    SELECT s.id, strftime(s.time, '%Y-%m'), l.bucket, CASE WHEN s.descendants >= {MIN_COMMENTS} THEN 1 ELSE {SAMPLE_MOD} END
    FROM {_src(source_files())} s JOIN lab l USING (id) WHERE s.type = 1 ORDER BY s.id""").fetchall()]
assert len(story_rows) == sum(r["labeled"] for r in pq.read_table(DATA / "topicmix" / "by_month.parquet").to_pylist()), \
    "story labels don't add up to topic_mix/by_month.csv"
assert {r["bucket"] for r in story_rows} <= set(BUCKETS), "unknown topic code"
write_csv("topic_mix/story_labels.csv", ["id", "month", "bucket", "weight"], story_rows)

# ---------------------------------------------------------------------------------------------- calls and cost
calls = []
for t in ("L1", "L2", "L3"):
    for sid, d in sorted(main[t].items()):
        u = d.get("usage") or {}
        calls.append({"task": t, "subject": sid, "effort": d.get("effort"), "dossier_est_tokens": d["dossier"]["est_tokens"],
                      **{k: u.get(k) for k in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens",
                                               "ttft_s", "latency_s", "finish_reason", "list_cost", "opus_cost")}})
for s in newtech["subjects"]:
    u = s["usage"]
    calls.append({"task": "new_to_the_model", "subject": s["id"], "dossier_est_tokens": s["dossier"].get("est_tokens"),
                  **{k: u.get(k) for k in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens",
                                           "ttft_s", "latency_s", "finish_reason", "list_cost", "opus_cost")}})
u = discover["usage"]
calls.append({"task": "new_to_the_model_discover", "subject": "all", **u})
for u in cat["usage"]:
    calls.append({"task": f"judge_stage_{u['stage']}", "subject": "all", "effort": cat.get("effort"),
                  **{k: u.get(k) for k in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens",
                                           "latency_s", "finish_reason")}})
write_csv("calls.csv", ["task", "subject", "effort", "dossier_est_tokens", "prompt_tokens", "cached_tokens", "completion_tokens",
                        "reasoning_tokens", "ttft_s", "latency_s", "finish_reason", "list_cost", "opus_cost"], calls)

agg: dict = defaultdict(lambda: defaultdict(float))
for line in (RUNS / "ledger.jsonl").open():
    r = json.loads(line)
    a = agg[r.get("pass") or "?"]
    a["attempts"] += 1
    if not r.get("ok"):
        a["errors"] += 1
        continue
    a["calls"] += 1
    for k in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "list_cost", "opus_cost"):
        a[k] += r.get(k) or 0
cost_cols = ["calls", "errors", "prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "list_cost", "opus_cost"]
rows = [{"pass": p, **{k: round(a[k], 2) if "cost" in k else int(a[k]) for k in cost_cols}} for p, a in sorted(agg.items())]
rows.append({"pass": "all", **{k: round(sum(a[k] for a in agg.values()), 2) if "cost" in k else int(sum(a[k] for a in agg.values()))
                                for k in cost_cols}})
write_csv("cost_by_pass.csv", ["pass", *cost_cols], rows)

# ---------------------------------------------------------------------------------------------- ablations
rows = []
for s, arms in abl1.items():
    for arm, rs in arms.items():
        for r in rs or []:
            if ok("ablation_l1", [r["claim"]], [r["cid"], *r["evidence"], *r.get("retros", [])]):
                rows.append({"arm": arm, "subject": s, "comment_id": r["cid"], "verdict": r["verdict"], "claim": r["claim"],
                             "evidence_ids": ids(r["evidence"]), "retrospective_ids": ids(r.get("retros", []))})
write_csv("ablations/l1_arms.csv", ["arm", "subject", "comment_id", "verdict", "claim", "evidence_ids", "retrospective_ids"], rows)
write_csv("ablations/l1_hand_audit_arm_d.csv", ["subject", "comment_id", "year", "claim", "verdict", "audit", "note"],
          [{**i, "comment_id": i["cid"]} for i in jl(ABL / "D_audit.json")["items"]
           if ok("ablation_l1", [i["claim"], i.get("note", "")], [i["cid"]])])

rows = []
for s, arms in abl2.items():
    for arm, rs in arms.items():
        for r in rs or []:
            if ok("ablation_l2", [r["issue"], r.get("desc", "")], r["evidence"]):
                rows.append({"arm": arm, "subject": s, "issue": r["issue"], "description": r.get("desc"), "first_seen": r["first"],
                             "last_seen": r["last"], "status": r["status"], "evidence_ids": ids(r["evidence"])})
write_csv("ablations/l2_arms.csv", ["arm", "subject", "issue", "description", "first_seen", "last_seen", "status", "evidence_ids"], rows)
write_csv("ablations/l2_hand_audit_faded.csv", ["subject", "issue", "desc", "c_status", "c_span", "b_status", "b_span", "right", "note"],
          [i for i in jl(ABL / "L2" / "audit_faded.json")["items"] if ok("ablation_l2", [i["issue"], i["desc"], i.get("note", "")], [])])

rows = []
for (arm, s), rs in sorted(abl3.items()):
    for r in rs:
        if "phase" in r and ok("ablation_l3", [r["view"]], r["evidence"]):
            rows.append({"arm": arm, "subject": s, "kind": "phase", "start": r["start"], "end": r["end"], "stance": r["stance"],
                         "text": r["view"], "ids": ids(r["evidence"])})
        elif "flip" in r and ok("ablation_l3", [r["what"]], r["trigger"]):
            rows.append({"arm": arm, "subject": s, "kind": "flip", "start": r["when"], "change": r["change"], "text": r["what"],
                         "ids": ids(r["trigger"])})
write_csv("ablations/l3_arms.csv", ["arm", "subject", "kind", "start", "end", "stance", "change", "text", "ids"], rows)
write_csv("ablations/l3_hand_check.csv", ["subject", "flip_month", "class", "note"],
          [{"subject": a, "flip_month": b, "class": c, "note": n} for a, b, c, n in ablation_l3.HANDCHECK])

# ---------------------------------------------------------------------------------------------- final scan
HANDLES = set(BY.values()) - REVIEWED_WORDS


def strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from strings(v)


_checked: dict[str, tuple[bool, list]] = {}  # same value, same verdict (story_labels.csv repeats 25 codes 500K times)


def check(v: str) -> tuple[bool, list]:
    if v not in _checked:
        _checked[v] = (is_political(v), user_hits(v, HANDLES, SAFE))
    return _checked[v]


problems = []
for rel in sorted(WRITTEN):
    p = OUT / rel
    if p.suffix == ".csv":
        with p.open(newline="") as f:
            for n, r in enumerate(csv.DictReader(f), 2):
                for col, v in r.items():
                    if not v or v.replace(".", "").replace("-", "").replace(" ", "").isdigit():
                        continue
                    political, hits = check(v)
                    if (rel, col) not in TEXT_OK_POLITICAL and political:
                        problems.append((rel, n, col, "political", v[:90]))
                    if hits:
                        problems.append((rel, n, col, f"handle {sorted(set(hits))}", v[:90]))
    else:  # JSON: string values only (key names such as the count "politics" are not content)
        for v in strings(jl(p)):
            if is_political(v):
                problems.append((rel, 0, "", "political", v[:90]))
            if hits := user_hits(v, HANDLES, SAFE):
                problems.append((rel, 0, "", f"handle {sorted(set(hits))}", v[:90]))

print(json.dumps({"files": WRITTEN, "dropped": {f"{a}/{b}": n for (a, b), n in sorted(DROPPED.items())}}, indent=1))
if problems:
    for x in problems:
        print("SCAN", *x, file=sys.stderr)
    for p in OUT.iterdir():
        if p.name not in KEEP:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    sys.exit(f"{len(problems)} cells failed the final scan; the export was deleted")
print("final scan: clean", file=sys.stderr)

readme = OUT / "README.md"
if readme.exists():
    start, end = "<!-- files: generated by scripts/export_dataset.py -->", "<!-- /files -->"
    text = readme.read_text()
    size = lambda rel: f"{max(1, round((OUT / rel).stat().st_size / 1024)):,} KB"
    table = "\n".join(["| File | Rows | Size |", "|---|---:|---:|",
                       *[f"| [{rel}]({rel}) | {n:,} | {size(rel)} |" if rel.endswith(".csv") else f"| [{rel}]({rel}) | – | {size(rel)} |"
                         for rel, n in WRITTEN.items()]])
    built = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    a, b = text.index(start), text.index(end)
    readme.write_text(text[:a] + start + f"\n\nBuilt {built} from run `{NAME}`.\n\n" + table + "\n\n" + text[b:])

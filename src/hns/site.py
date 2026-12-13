"""Static results site: site/page.html (hand-written page) + site/data/*.json (generated here).

`hns site` writes the data files and site/index.html (page.html wrapped in a full HTML document, for
GitHub Pages). No model call. Content rules apply here too: the L1 rows are already filtered by
l1_report; L2 rows go through the same politics filter and username check before they're written.
"""

from __future__ import annotations

import json
import re
import statistics as st
from datetime import datetime, timezone
from pathlib import Path

import pyarrow.parquet as pq

from hns.config import ROOT
from hns.guards import is_political
from hns.passes.longctx import DOSSIERS, OUT as LC_OUT

SITE = ROOT / "site"
HEADLINE = ("came_true", "came_false", "partly")


def _ym(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m")


def _distance(name: str, rows: list[dict]) -> dict:
    """Where each judged prediction and its farthest outcome sat inside the same dossier (est tokens)."""
    dist = []
    for sid in sorted({r["subject"] for r in rows}):
        p = DOSSIERS / name / "L1" / f"{sid}.txt"
        text = p.read_text()
        tpc = json.loads(p.with_suffix(".json").read_text())["est_tokens"] / len(text)
        pos = {int(m.group(1)): m.start() for m in re.finditer(r"^#C (\d+)", text, re.M)}
        for r in rows:
            if r["subject"] == sid and r["verdict"] in HEADLINE and r["cid"] in pos:
                d = [abs(pos[e] - pos[r["cid"]]) * tpc for e in r["evidence"] if e in pos]
                if d:
                    dist.append(max(d))
    gaps = [r["gap_days"] / 365.25 for r in rows if r["verdict"] in HEADLINE]
    share = lambda xs, x: round(100 * sum(v >= x for v in xs) / len(xs))
    return {"tokens_median": round(st.median(dist)), "tokens_ge_100k": share(dist, 1e5),
            "tokens_ge_1m": share(dist, 1e6), "years_median": round(st.median(gaps), 1),
            "years_ge_10": share(gaps, 10)}


def _l2(name: str, subjects: dict[str, str], safe: set[str]) -> dict:
    from hns.l1_report import _lookup, user_hits

    files = sorted((LC_OUT / name / "L2").glob("*.json"))
    raw = {f.stem: json.loads(f.read_text()) for f in files}
    ids = {x for d in raw.values() for r in d["rows"] for x in r.get("evidence", [])}
    times, by, _ = _lookup(ids)
    subs, issues, dropped = [], [], {"political": 0, "username": 0}
    for sid, d in sorted(raw.items()):
        longest = next((r["longest"] for r in d["rows"] if "longest" in r), [])
        n = 0
        for r in d["rows"]:
            if "issue" not in r:
                continue
            if is_political(r["issue"], r["desc"]):
                dropped["political"] += 1
                continue
            handles = {by[x] for x in r["evidence"] if x in by}
            if user_hits(r["desc"], handles, safe) or user_hits(r["issue"], handles, safe):
                dropped["username"] += 1
                continue
            issues.append({"s": sid, "i": r["issue"], "d": r["desc"], "f": r["first"], "l": r["last"],
                           "st": r["status"], "ev": [[x, _ym(times[x])] for x in r["evidence"] if x in times],
                           "lg": r["issue"] in longest})
            n += 1
        subs.append({"id": sid, "name": subjects.get(sid, sid), "n": n, "lc": d.get("low_confidence")})
    return {"subjects": subs, "issues": issues, "dropped": dropped}


def _l3(name: str, subjects: dict[str, str], safe: set[str]) -> dict:
    from hns.l1_report import _lookup, user_hits

    raw = {f.stem: json.loads(f.read_text()) for f in sorted((LC_OUT / name / "L3").glob("*.json"))}
    ids = {x for d in raw.values() for r in d["rows"] for x in r.get("evidence", []) + r.get("trigger", [])}
    times, by, _ = _lookup(ids)
    dated = lambda xs: [[x, _ym(times[x])] for x in xs if x in times]
    out, dropped = [], {"political": 0, "username": 0}
    for sid, d in raw.items():
        items = []
        for r in d["rows"]:
            text = r.get("view") or r.get("what") or ""
            cited = r.get("evidence", []) + r.get("trigger", [])
            if is_political(text):
                dropped["political"] += 1
                continue
            if user_hits(text, {by[x] for x in cited if x in by}, safe):
                dropped["username"] += 1
                continue
            if "phase" in r:
                items.append({"k": "p", "a": r["start"], "b": r["end"], "st": r["stance"], "x": r["view"], "ev": dated(r["evidence"])})
            elif "flip" in r:
                items.append({"k": "f", "a": r["when"], "ch": r["change"], "x": r["what"], "ev": dated(r["trigger"])})
        if items:
            out.append({"id": sid, "name": subjects.get(sid, sid), "items": items})
    return {"subjects": out, "dropped": dropped}


def _ablation(name: str) -> dict:
    """Totals of the L1, L2 and L3 ablations and their hand checks (re-scored here, no model call)."""
    from hns import ablation, ablation_l2, ablation_l3
    from hns.config import ROOT, RUNS

    l1 = ablation.score(name, ablation.ABL_SUBJECTS.split(","))
    t1 = {}
    for k in "CABDE":
        xs = [r[k] for r in l1.values() if r.get(k)]
        if xs:
            t1[k] = {"judged": sum(x["judged"] for x in xs), "ge5y": sum(x["ge5y"] for x in xs)}
            if k != "C":
                t1[k] |= {"c_long": sum(x["full_long_5y"] for x in xs), "c_long_kept": sum(x["full_long_5y_kept"] for x in xs),
                          "c_false": sum(x["c_false"] for x in xs), "c_false_same": sum(x["c_false_same"] for x in xs)}
            mix = {v: sum(x["mix"][v] for x in xs) for v in ("came_true", "partly", "came_false")}
            t1[k]["false_share"] = round(mix["came_false"] / max(1, sum(mix.values())), 3)
    l2 = ablation_l2.score(name, ablation_l2.L2_SUBJECTS.split(","))
    t2 = {"C": {"issues": sum(r["C"]["issues"] for r in l2.values())}}
    for k in "AB":
        xs = [r[k] for r in l2.values() if r.get(k)]
        t2[k] = {kk: sum(x[kk] for x in xs) for kk in ("issues", "matched", "c_issues", "status_same", "c_long_open", "c_long_open_same")}
    l3 = ablation_l3.score(name, ablation_l3.L3_SUBJECTS.split(","))
    done3 = [r for k, r in l3.items() if not k.startswith("_") and r.get("A") and "matched" in r["A"]]
    t3 = {"subjects": len(done3), "c_flips": sum(r["A"]["c_flips"] for r in done3), "matched": sum(r["A"]["matched"] for r in done3),
          "a_flips": sum(r["A"]["flips"] for r in done3)} | l3.get("_extras", {}) if done3 else None
    jl = lambda p: json.loads(p.read_text()) if p.exists() else None
    d_audit = jl(RUNS / "ablation" / name / "D_audit.json")
    l2_audit = jl(RUNS / "ablation" / name / "L2" / "audit_faded.json")
    count = lambda items, key: {v: sum(1 for i in items if i[key] == v) for v in sorted({i[key] for i in items})}
    small, big = ablation_l3.L3_SUBJECTS.split(","), ablation_l3.BIG_SUBJECTS.split(",")
    l3s = {"all": {k: ablation_l3.arm_stats(name, small + big, k) for k in ("C", "C2", "A", "S", "S2", "R")}}
    hc = [h[2] for h in ablation_l3.HANDCHECK]
    l3s["handcheck"] = {k: hc.count(k) for k in ("thread", "real", "unclear")}
    return {"l1": t1, "l2": t2, "l3": t3, "l3s": l3s,
            "l1_d_audit": count(d_audit["items"], "audit") if d_audit else None,
            "l2_faded_audit": count(l2_audit["items"], "right") if l2_audit else None}


def build(catalog: Path, name: str) -> dict:
    cat = json.loads(catalog.read_text())
    subjects = {s["subject_id"]: s["name"] for s in cat["subjects"]}
    rows = pq.read_table(LC_OUT / name / "L1_predictions.parquet").to_pylist()
    consensus = json.loads((LC_OUT / name / "L1_consensus.json").read_text())
    audit_p = LC_OUT / name / "L1_audit.json"
    audit = json.loads(audit_p.read_text()) if audit_p.exists() else None

    l1_subs = []
    for sid in sorted({r["subject"] for r in rows}):
        rs = [r for r in rows if r["subject"] == sid]
        c = {v: sum(1 for r in rs if r["verdict"] == v) for v in
             ("came_true", "came_false", "partly", "unresolved", "unclear", "too_soon", "model_knowledge")}
        l1_subs.append({"id": sid, "name": subjects.get(sid, sid), "consensus": consensus.get(sid, ""), "c": c})
    preds = [{"s": r["subject"], "c": r["cid"], "t": _ym(r["time"]), "v": r["verdict"], "cl": r["claim"],
              "ev": [[x, _ym(t)] for x, t in zip(r["evidence"], r["ev_times"])], "to": r["title_only"]}
             for r in sorted(rows, key=lambda r: r["time"])]
    eras = []
    for e in cat["eras"]:
        es = [r for r in rows if e["start"] <= _ym(r["time"]) <= e["end"] and r["verdict"] in HEADLINE]
        eras.append({"name": e["name"], "start": e["start"][:4], "end": e["end"][:4],
                     **{v: sum(1 for r in es if r["verdict"] == v) for v in HEADLINE}})
    judged = [r for r in rows if r["verdict"] in HEADLINE]
    t = sum(r["verdict"] == "came_true" for r in judged)
    f = sum(r["verdict"] == "came_false" for r in judged)
    p = sum(r["verdict"] == "partly" for r in judged)
    meta = {"built": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "run": name,
            "l1": {"subjects": len(l1_subs), "predictions": len(rows), "judged": len(judged),
                   "came_true": t, "came_false": f, "partly": p,
                   "hit": round(100 * t / (t + f)), "hit_half": round(100 * (t + 0.5 * p) / (t + f + p)),
                   **_distance(name, rows)},
            "audit": None if not audit else {
                k: sum(1 for i in audit["items"] if i["audit"] == k)
                for k in ("supported", "strength_off", "not_forecast", "wrong")},
            "eras": eras}
    from hns.l1_report import entity_words

    l2 = _l2(name, subjects, entity_words(cat))
    meta["l2"] = {"subjects": len(l2["subjects"]), "issues": len(l2["issues"]), "planned": sum(
        1 for s in cat["subjects"] if "L2" in s["tasks"])}
    l3 = _l3(name, subjects, entity_words(cat))
    meta["l3"] = {"subjects": len(l3["subjects"]), "phases": sum(i["k"] == "p" for s in l3["subjects"] for i in s["items"]),
                  "flips": sum(i["k"] == "f" for s in l3["subjects"] for i in s["items"])}

    data = SITE / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "ablation.json").write_text(json.dumps(_ablation(name), separators=(",", ":")))
    (data / "meta.json").write_text(json.dumps(meta, separators=(",", ":")))
    (data / "l1.json").write_text(json.dumps({"subjects": l1_subs, "preds": preds}, separators=(",", ":")))
    (data / "l2.json").write_text(json.dumps(l2, separators=(",", ":")))
    (data / "l3.json").write_text(json.dumps(l3, separators=(",", ":")))
    write_index()
    return {"l1_subjects": len(l1_subs), "preds": len(preds), "l2_subjects": len(l2["subjects"]),
            "l2_issues": len(l2["issues"]), "dropped_l2": l2["dropped"], "l3": meta["l3"], "dropped_l3": l3["dropped"],
            **meta["l1"]}


# Where the static site is served. GitHub Pages for this repo by default; link previews need an absolute image URL.
SITE_URL = "https://rage-engage.github.io/hn-hindsight/"
DESCRIPTION = ("SubQ Savant read 20 years of Hacker News, one whole subject history per call. Predictions judged against "
               "what HN said later, problems that never got fixed, when HN changed its mind, and which AI tools commenters use and leave.")


def write_index(site_url: str = SITE_URL) -> None:
    """site/index.html: page.html wrapped in a full document, with link-preview tags (og.png is made by scripts/cards.py)."""
    page = (SITE / "page.html").read_text()
    og = (f'<meta name="description" content="{DESCRIPTION}">\n'
          f'<meta property="og:type" content="website">\n<meta property="og:title" content="HN Hindsight">\n'
          f'<meta property="og:description" content="{DESCRIPTION}">\n<meta property="og:url" content="{site_url}">\n'
          f'<meta property="og:image" content="{site_url}og.png">\n<meta property="og:image:width" content="1200">\n'
          f'<meta property="og:image:height" content="630">\n<meta name="twitter:card" content="summary_large_image">\n'
          f'<meta name="twitter:image" content="{site_url}og.png">\n')
    (SITE / "index.html").write_text(
        '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n' + og +
        "<style>:root{padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}"
        "body{margin:0;font:14px system-ui,sans-serif}img{max-width:100%}[hidden]{display:none!important}</style>\n"
        "</head>\n<body>\n" + page + "\n</body>\n</html>\n")

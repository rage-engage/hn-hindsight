"""L1 aggregation: "Did HN call it?"

Savant's L1 lines are parsed at run time (longctx.parse). This step applies the integrity rules that need
item timestamps, then tallies verdicts by subject and by the Judge's eras and writes a public report.

Rules, in order (each one is counted in the report):
1. Outcome evidence must be at least MIN_DAYS after the prediction. A same-week reply is a reaction,
   not an outcome. A came_true / came_false / partly verdict left with no evidence becomes `too_soon`.
2. Verdicts with no in-context evidence are already `model_knowledge` (parse time). Neither counts in
   headline numbers.
3. Politics is count-only: a prediction whose claim matches the political-term filter is dropped.
4. No usernames: claims are checked against the handles of every comment they cite (looked up locally),
   and a hit drops the claim from the report.

No model call happens here.
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from hns.config import ROOT
from hns.dossier import ITEMS
from hns.guards import is_political, username_hits
from hns.pack import _con, _src, source_files
from hns.passes.longctx import OUT

MIN_DAYS = 90
HEADLINE = ("came_true", "came_false", "partly")
REPORT = ROOT / "reports" / "l1_did_hn_call_it.md"


def _lookup(ids: set[int]) -> tuple[dict[int, float], dict[int, str], set[int]]:
    """Epoch seconds from the items table, lowercased author handles from the raw data (local only),
    and which of the ids are stories rather than comments."""
    con = _con()
    con.register("want", pa.table({"id": pa.array(sorted(ids), pa.int64())}))
    got = con.sql(f"SELECT i.id, epoch(i.time), i.kind FROM read_parquet('{ITEMS}/*.parquet') i "
                  "JOIN want w ON i.id = w.id").fetchall()
    times = {i: t for i, t, _ in got}
    stories = {i for i, _, k in got if k == "S"}
    by = dict(con.sql(f"""SELECT s.id::BIGINT, lower(s."by") FROM {_src(source_files())} s
                          JOIN want w ON s.id::BIGINT = w.id WHERE s."by" <> ''""").fetchall())
    return times, by, stories


def entity_words(cat: dict) -> set[str]:
    """Lowercased words of the catalog's entity names and aliases. Some HN accounts are named after products
    ("sqlite"), so these words are never treated as usernames."""
    words = set()
    for e in cat.get("entities", []):
        for s in [e.get("name", ""), *e.get("aliases", []), *e.get("case_sensitive_aliases", [])]:
            words |= {w.lower() for w in re.findall(r"[A-Za-z0-9_\-]+", s)}
    return words


def user_hits(text: str, handles: set[str], safe: set[str]) -> list[str]:
    return [w for w in username_hits(text, handles) if w.lower() not in safe]


def _era(eras: list[dict], ts: float) -> str:
    ym = datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m")
    for e in eras:
        if e["start"] <= ym <= e["end"]:
            return e["name"]
    return "?"


def _rate(c: Counter) -> str:
    """Hit rate: came_true over came_true + came_false; partly counted as half in the second figure."""
    t, f, p = c["came_true"], c["came_false"], c["partly"]
    if t + f == 0:
        return "–"
    strict = t / (t + f)
    half = (t + 0.5 * p) / (t + f + p)
    return f"{strict:.0%} ({half:.0%})"


def aggregate(catalog: Path, name: str, min_days: int = MIN_DAYS) -> dict:
    cat = json.loads(catalog.read_text())
    subjects = {s["subject_id"]: s["name"] for s in cat["subjects"]}
    eras = cat["eras"]
    safe = entity_words(cat)
    files = sorted((OUT / name / "L1").glob("*.json"))
    raw = {f.stem: json.loads(f.read_text()) for f in files}

    ids: set[int] = set()
    for d in raw.values():
        for r in d["rows"]:
            if "cid" in r:
                ids |= {r["cid"], *r["evidence"], *r["retros"]}
    times, by, stories = _lookup(ids)

    stats = Counter()
    rows, consensus = [], {}
    for sid, d in raw.items():
        for r in d["rows"]:
            if "consensus" in r:
                if not is_political(r["consensus"]):
                    consensus[sid] = r["consensus"]
                continue
            stats["predictions"] += 1
            t0 = times.get(r["cid"])
            if t0 is None:
                stats["no_time"] += 1
                continue
            if is_political(r["claim"]):
                stats["political_dropped"] += 1
                continue
            handles = {by[x] for x in (r["cid"], *r["evidence"], *r["retros"]) if x in by}
            if user_hits(r["claim"], handles, safe):
                stats["username_dropped"] += 1
                continue
            ev = [x for x in r["evidence"] if x in times and times[x] - t0 >= min_days * 86400]
            v = r["verdict"]
            if v in HEADLINE and not ev:
                v = "too_soon"
                stats["too_soon"] += 1
            stats["evidence_ids_too_soon"] += len(r["evidence"]) - len(ev)
            rows.append({"subject": sid, "cid": r["cid"], "time": t0, "era": _era(eras, t0),
                         "verdict_model": r["verdict"], "verdict": v, "evidence": ev, "retros": r["retros"],
                         "claim": r["claim"], "title_only": bool(ev) and all(x in stories for x in ev),
                         "gap_days": round((max(times[x] for x in ev) - t0) / 86400) if ev else None,
                         "ev_times": [times[x] for x in ev]})

    for sid in list(consensus):
        handles = {by[x] for r in raw[sid]["rows"] if "cid" in r
                   for x in (r["cid"], *r["evidence"], *r["retros"]) if x in by}
        if user_hits(consensus[sid], handles, safe):
            del consensus[sid]
            stats["consensus_username_dropped"] += 1
    out = OUT / name / "L1_predictions.parquet"
    pq.write_table(pa.Table.from_pylist(rows), out)
    (OUT / name / "L1_consensus.json").write_text(json.dumps(consensus, indent=1))
    _write_report(rows, stats, consensus, subjects, eras, name, min_days)
    return {"subjects": len(raw), "rows": len(rows), **stats, "out": str(out), "report": str(REPORT)}


def _link(i: int) -> str:
    return f"[{i}](https://news.ycombinator.com/item?id={i})"


def _year(ts: float) -> int:
    return datetime.fromtimestamp(ts, timezone.utc).year


def _write_report(rows, stats, consensus, subjects, eras, name, min_days) -> None:
    allv = Counter(r["verdict"] for r in rows)
    by_sub = defaultdict(Counter)
    by_era = defaultdict(Counter)
    for r in rows:
        by_sub[r["subject"]][r["verdict"]] += 1
        by_era[r["era"]][r["verdict"]] += 1
    judged = sum(allv[v] for v in HEADLINE)

    L = [f"# Did HN call it? (L1, run `{name}`)", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `hns lc report`, with no model call. "
         f"Source: one Savant call per subject over its full 2006 → 2026 dossier (`runs/longctx/{name}/L1`).", "",
         "## How to read this", "",
         "- Savant found the checkable predictions in each subject's history and judged each one against what HN "
         "itself said later, citing those later comments.",
         f"- **Integrity rules applied here:** outcome evidence must be **at least {min_days} days** after the "
         "prediction (HN ids and timestamps from our items table). A verdict left without such evidence becomes "
         "`too_soon`. A verdict with no in-context evidence at all is `model_knowledge`. Neither counts below.",
         "- **Hit rate** = came_true ÷ (came_true + came_false). The figure in brackets counts `partly` as half.",
         "- Claims are Savant's paraphrases (≤15 words), not quotes. Open the linked comment for the original.", "",
         "## Totals", "",
         "| | n |", "|---|---:|",
         f"| Predictions Savant returned | {stats['predictions']} |",
         f"| Dropped: politics filter | {stats['political_dropped']} |",
         f"| Dropped: username check | {stats['username_dropped']} |",
         f"| Dropped: no timestamp | {stats['no_time']} |",
         f"| Kept | {len(rows)} |",
         f"| Evidence ids removed by the {min_days}-day rule | {stats['evidence_ids_too_soon']} |",
         f"| Verdicts moved to `too_soon` | {stats['too_soon']} |", "",
         "| Verdict | n |", "|---|---:|"]
    for v in ("came_true", "came_false", "partly", "unresolved", "unclear", "too_soon", "model_knowledge"):
        L.append(f"| {v} | {allv[v]} |")
    title_only = [r for r in rows if r["verdict"] in HEADLINE and r["title_only"]]
    with_comment = Counter(r["verdict"] for r in rows if r["verdict"] in HEADLINE and not r["title_only"])
    L += ["", f"**Judged against later HN evidence: {judged}. Hit rate: {_rate(allv)}.**", "",
          f"Robustness: {len(title_only)} of these verdicts cite only story titles as evidence. In a hand audit of 40 "
          "verdicts ([l1_audit.md](l1_audit.md)), title-only evidence was wrong 3 times in 7, and comment-backed evidence "
          f"2 times in 33. Without the title-only verdicts: {sum(with_comment.values())} judged, hit rate "
          f"{_rate(with_comment)}.", "",
          "## By era (the Judge's eras, by prediction date)", "",
          "| Era | Years | Judged | true | false | partly | Hit rate |", "|---|---|---:|---:|---:|---:|---:|"]
    for e in eras:
        c = by_era.get(e["name"], Counter())
        n = sum(c[v] for v in HEADLINE)
        if n:
            yrs = e["start"][:4] if e["start"][:4] == e["end"][:4] else f"{e['start'][:4]}–{e['end'][:4]}"
            L.append(f"| {e['name']} | {yrs} | {n} | {c['came_true']} | "
                     f"{c['came_false']} | {c['partly']} | {_rate(c)} |")
    L += ["", "## By subject", "",
          "| Subject | Judged | true | false | partly | unresolved | excluded | Hit rate |",
          "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for sid in sorted(by_sub, key=lambda s: -sum(by_sub[s][v] for v in HEADLINE)):
        c = by_sub[sid]
        L.append(f"| {subjects.get(sid, sid)} | {sum(c[v] for v in HEADLINE)} | {c['came_true']} | "
                 f"{c['came_false']} | {c['partly']} | {c['unresolved'] + c['unclear']} | "
                 f"{c['too_soon'] + c['model_knowledge']} | {_rate(c)} |")
    L += ["", "## Longest-range calls", "",
          "Resolved predictions with the longest gap between the prediction and its latest cited outcome.", "",
          "| Subject | Predicted | Claim (paraphrase) | Verdict | Settled by |", "|---|---|---|---|---|"]
    resolved = sorted((r for r in rows if r["verdict"] in ("came_true", "came_false")), key=lambda r: -r["gap_days"])
    seen = Counter()
    for r in resolved:
        if seen[r["subject"]] >= 2:
            continue
        seen[r["subject"]] += 1
        L.append(f"| {subjects.get(r['subject'], r['subject'])} | {_year(r['time'])}, {_link(r['cid'])} | "
                 f"{r['claim']} | {r['verdict']} | {', '.join(_link(x) for x in r['evidence'][:3])} |")
        if sum(seen.values()) >= 20:
            break
    L += ["", "## Savant's one-line verdict per subject", "",
          "Each subject's final CONSENSUS line, written by Savant after reading the whole history.", ""]
    for sid in sorted(consensus):
        L.append(f"- **{subjects.get(sid, sid)}:** {consensus[sid]}")
    REPORT.write_text("\n".join(L) + "\n")

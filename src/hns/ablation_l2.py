"""L2 ablation: does "what was never fixed?" need long context?

The same L2 task (merge 20 years of complaints into canonical issues, with first seen, last seen and status) runs:
- A2. Chunked: ~100K-token time slices with the same instructions, then a merge call over the slices' issue lines.
- B2. Vector RAG, handed C's issues: for each issue, the most similar comments from the whole history (~16K tokens,
  any year), from which Savant re-derives first seen, last seen and status.
- C.  Full context: the main run (runs/longctx/<name>/L2).

No ground truth exists for L2, so scoring compares the arms to C and to the evidence each one cites; a hand check of
the disagreements decides who was right. Same model, effort, output format and parse as the main run.
"""

from __future__ import annotations

import json
import re
import statistics as st
from datetime import datetime, timezone
from pathlib import Path

from hns.ablation import CHUNK_EST, MAP_MAX_TOKENS, MERGE_MAX_TOKENS, RAG_CALL, RAG_PER_PRED, Unit, _C, _P, _T, _call, _ids, _save, slices
from hns.config import ROOT, RUNS
from hns.passes.longctx import DOSSIERS, L2_INSTRUCTIONS, OUT as LC_OUT, parse

OUT = RUNS / "ablation"
L2_SUBJECTS = "cloud-hosting-costs,vcs-migrations,web-servers,single-board-computers"

SLICE_NOTE = ("Note: this context is ONE TIME SLICE (part {k} of {n}, {d0} to {d1}) of the subject's history, not the "
              "whole of it. First and last seen are within this slice, and status is as of the end of this slice.\n\n")

MERGE_INSTRUCTIONS = """Above are the issue lines extracted from {n} consecutive time slices of one subject's Hacker News complaints and requests, oldest first. Each slice was read on its own, so first seen, last seen and status in each line are relative to that slice only. The whole history ends {end}.

Task: merge them into canonical issues across the whole history (at most 40, the most persistent first).
Write one line per issue:
<issue slug> | <first seen YYYY-MM> | <last seen YYYY-MM> | <status> | <evidence ids> | <at most 15 words describing the issue>
status: still_open (raised within the last 12 months of this history) | fixed (it stopped AND a comment says it was fixed; include that comment id) | faded (stopped, with no evidence it was fixed) | recurring (went quiet, then came back)
evidence ids: 3-8 comment ids from the lines above, spanning the issue's lifetime (earliest, latest, and the fix if any).
Then one final line:
LONGEST | <the issue slugs of the 3 longest-running unresolved issues>
No usernames. Plain text only."""

RAG_INSTRUCTIONS = """Above are recurring complaints or requests about one subject on Hacker News. Each issue is followed by the Hacker News comments most similar to it, found by embedding search over the subject's full history (2006 to {end}), shown in time order.
Lines: #T = thread title, #P = parent comment snippet, #C <id> ^<parent> | <date> | <text>.

Task: for each issue, using only the retrieved comments, say when it was first and last raised and what its status is as of {end}.
Write one line per issue, in the order given, keeping its slug:
<issue slug> | <first seen YYYY-MM> | <last seen YYYY-MM> | <status> | <evidence ids> | <at most 15 words describing the issue>
status: still_open (raised within the last 12 months of this history) | fixed (it stopped AND a comment says it was fixed; include that comment id) | faded (stopped, with no evidence it was fixed) | recurring (went quiet, then came back)
evidence ids: 3-8 retrieved comment ids spanning the issue's lifetime (earliest, latest, and the fix if any).
No usernames. Plain text only."""


# ------------------------------------------------------------------ dossier

def load(name: str, sid: str, task: str = "L2") -> tuple[str, list[Unit], float, str]:
    """Header block (subject line + yearly counts + section line), units, est tokens per char, last date.
    L2 and L3 dossiers share this layout."""
    p = DOSSIERS / name / task / f"{sid}.txt"
    text = p.read_text()
    tpc = json.loads(p.with_suffix(".json").read_text())["est_tokens"] / len(text)
    head, units, title, pend, body = [], [], "", [], False
    for line in text.splitlines():
        if not body:
            head.append(line)
            body = line.startswith("## ") and not line.startswith("## Yearly")
            continue
        if _T.match(line):
            title, pend = line, []
        elif _P.match(line):
            pend = [line]
        elif m := _C.match(line):
            units.append(Unit("A", m.group(3), int(m.group(1)), title, [*pend, line]))
            pend = []
        elif line.strip() and units:
            units[-1].lines.append(line)
    return "\n".join(head).rstrip() + "\n", units, tpc, max(u.date for u in units)[:7]


def render(head: str, units: list[Unit]) -> str:
    out, last = [head], None
    for u in sorted(units, key=lambda u: (u.date, u.cid)):
        if u.title and u.title != last:
            out.append(u.title)
            last = u.title
        out += u.lines
    return "\n".join(out) + "\n"


def _keep_lines(text: str) -> str:
    keep = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 6 and parts[0] != "LONGEST":
            keep.append(line.strip())
    return "\n".join(keep)


def plan(name: str, subjects: list[str]) -> dict:
    res = {}
    for sid in subjects:
        _, units, tpc, _ = load(name, sid)
        c = json.loads((LC_OUT / name / "L2" / f"{sid}.json").read_text())
        n_iss = sum(1 for r in c["rows"] if "issue" in r)
        res[sid] = {"est_tokens": round(sum(u.chars for u in units) * tpc), "A_calls": len(slices(units, tpc)) + 1,
                    "B_issues": n_iss, "B_calls": -(-n_iss * RAG_PER_PRED // RAG_CALL)}
    return res


# ------------------------------------------------------------------ arms

async def run_chunked(http, lim, name: str, sid: str, effort: str = "high") -> dict:
    import asyncio

    from hns.passes.p1_discover import _usage

    head, units, tpc, end = load(name, sid)
    ids = _ids(units)  # #C, #P and #T ids, as in the main run
    sl = slices(units, tpc, CHUNK_EST)
    d = OUT / name / "L2" / "A" / sid

    async def one(k: int, us: list[Unit]):
        f = d / f"c{k:02d}.json"
        if f.exists():
            return json.loads(f.read_text())
        text = render(head, us)
        note = SLICE_NOTE.format(k=k + 1, n=len(sl), d0=us[0].date, d1=us[-1].date)
        n = int(len(text) * tpc)
        await lim.acquire(n)
        try:
            r = await _call(http, text, note + L2_INSTRUCTIONS, MAP_MAX_TOKENS, "L2A-map", f"abl:L2A:{sid}:{k}", effort)
        finally:
            await lim.release(n)
        rows, rep = parse("L2", r.content or "", _ids(us))
        obj = {"k": k, "d0": us[0].date, "d1": us[-1].date, "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
        _save(f, obj)
        return obj

    maps = await asyncio.gather(*(one(k, us) for k, us in enumerate(sl)))
    f = d / "merge.json"
    if f.exists():
        return json.loads(f.read_text())
    body = [head.splitlines()[0], ""]
    for m in sorted(maps, key=lambda m: m["k"]):
        body += [f"## Slice {m['k'] + 1} of {len(sl)} ({m['d0']} to {m['d1']})", _keep_lines(m["raw"]), ""]
    text = "\n".join(body)
    n = int(len(text) * tpc)
    await lim.acquire(n)
    try:
        r = await _call(http, text, MERGE_INSTRUCTIONS.format(n=len(sl), end=end), MERGE_MAX_TOKENS, "L2A-merge",
                        f"abl:L2A:{sid}:merge", effort)
    finally:
        await lim.release(n)
    rows, rep = parse("L2", r.content or "", ids)
    obj = {"slices": len(sl), "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
    _save(f, obj)
    return obj


def rag_batches(name: str, sid: str) -> tuple[str, list[str], int]:
    """One block per C issue: the issue, then its most similar comments from any year (time order)."""
    import numpy as np
    from fastembed import TextEmbedding

    head, units, tpc, end = load(name, sid)
    issues = [r for r in json.loads((LC_OUT / name / "L2" / f"{sid}.json").read_text())["rows"] if "issue" in r]
    cache = OUT / name / "L2" / "B" / sid / "emb.npy"
    model = TextEmbedding("BAAI/bge-small-en-v1.5")
    if cache.exists():
        E = np.load(cache)
    else:
        E = np.array(list(model.embed([u.text()[:2000] for u in units], batch_size=64)), dtype=np.float32)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, E)
    Q = np.array(list(model.query_embed([f"{r['issue'].replace('-', ' ')}: {r['desc']}" for r in issues])), dtype=np.float32)
    E /= np.linalg.norm(E, axis=1, keepdims=True)
    Q /= np.linalg.norm(Q, axis=1, keepdims=True)
    blocks = []
    for qi, r in enumerate(issues):
        got, n = [], 0
        for j in np.argsort(-(E @ Q[qi])):
            t = units[j].chars * tpc
            if n + t > RAG_PER_PRED:
                break
            got.append(units[j])
            n += t
        lines = [f"### Issue {r['issue']}: {r['desc']}", "Retrieved comments (time order):"]
        last = None
        for u in sorted(got, key=lambda u: (u.date, u.cid)):
            if u.title and u.title != last:
                lines.append(u.title)
                last = u.title
            lines += u.lines
        blocks.append("\n".join(lines))
    out, cur, n = [], [], 0
    for b in blocks:
        t = len(b) * tpc
        if cur and n + t > RAG_CALL:
            out.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(b)
        n += t
    if cur:
        out.append("\n\n".join(cur))
    return head.splitlines()[0], out, len(issues)


async def run_rag(http, lim, name: str, sid: str, prepared: tuple[str, list[str], int], effort: str = "high") -> dict:
    import asyncio

    from hns.passes.p1_discover import _usage

    _, units, tpc, end = load(name, sid)
    ids = _ids(units)  # #C, #P and #T ids, as in the main run
    d = OUT / name / "L2" / "B" / sid
    header, batches, _ = prepared
    (d / "batches.json").parent.mkdir(parents=True, exist_ok=True)
    (d / "batches.json").write_text(json.dumps({"n": len(batches)}))

    async def one(k: int, body: str):
        f = d / f"b{k:02d}.json"
        if f.exists():
            return json.loads(f.read_text())
        text = header + "\n\n" + body
        n = int(len(text) * tpc)
        await lim.acquire(n)
        try:
            r = await _call(http, text, RAG_INSTRUCTIONS.format(end=end), MAP_MAX_TOKENS, "L2B-rag", f"abl:L2B:{sid}:{k}", effort)
        finally:
            await lim.release(n)
        rows, rep = parse("L2", r.content or "", ids)
        obj = {"k": k, "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
        _save(f, obj)
        return obj

    outs = await asyncio.gather(*(one(k, b) for k, b in enumerate(batches)))
    return {"batches": len(batches), "rows": [r for o in outs for r in o["rows"]]}


# ------------------------------------------------------------------ scoring (no model call)

def _arms(name: str, sid: str) -> dict[str, list[dict] | None]:
    iss = lambda rows: [r for r in rows if "issue" in r]
    c = LC_OUT / name / "L2" / f"{sid}.json"
    a = OUT / name / "L2" / "A" / sid / "merge.json"
    bd = OUT / name / "L2" / "B" / sid
    bs = sorted(bd.glob("b[0-9]*.json")) if bd.exists() else []
    nb = json.loads((bd / "batches.json").read_text())["n"] if (bd / "batches.json").exists() else -1
    return {"C": iss(json.loads(c.read_text())["rows"]) if c.exists() else None,
            "A": iss(json.loads(a.read_text())["rows"]) if a.exists() else None,
            "B": [r for f in bs for r in iss(json.loads(f.read_text())["rows"])] if bs and len(bs) == nb else None}


def _ym(s: str) -> float | None:
    m = re.match(r"(\d{4})-(\d{2})", s or "")
    return int(m.group(1)) + (int(m.group(2)) - 1) / 12 if m else None


def score(name: str, subjects: list[str], match_min: float = 0.80) -> dict:
    import numpy as np
    from fastembed import TextEmbedding

    from hns.l1_report import _lookup

    model = TextEmbedding("BAAI/bge-small-en-v1.5")
    emb = lambda rs: (lambda X: X / np.linalg.norm(X, axis=1, keepdims=True))(
        np.array(list(model.embed([f"{r['issue'].replace('-', ' ')}: {r['desc']}" for r in rs])), dtype=np.float32))
    arms = {s: _arms(name, s) for s in subjects}
    ids = {x for a in arms.values() for k in "ABC" if a[k] for r in a[k] for x in r["evidence"]}
    times, _, _ = _lookup(ids)
    yr = lambda t: datetime.fromtimestamp(t, timezone.utc).year + (datetime.fromtimestamp(t, timezone.utc).month - 1) / 12

    def describe(rows):
        ev_span = []
        for r in rows:
            ts = [times[x] for x in r["evidence"] if x in times]
            r["_ev_first"] = yr(min(ts)) if ts else None
            r["_ev_last"] = yr(max(ts)) if ts else None
            ev_span.append((r["_ev_last"] - r["_ev_first"]) if ts else 0)
        claimed = [(_ym(r["last"]) or 0) - (_ym(r["first"]) or 0) for r in rows]
        mix = {s: sum(r["status"] == s for r in rows) for s in ("still_open", "recurring", "faded", "fixed")}
        return {"issues": len(rows), "mix": mix, "span_claimed_median": round(st.median(claimed), 1) if claimed else None,
                "span_evidence_median": round(st.median(ev_span), 1) if ev_span else None,
                "open_10y_evidence": sum(1 for r, s in zip(rows, ev_span) if r["status"] in ("still_open", "recurring") and s >= 10)}

    res, pairs_out = {}, []
    for s in subjects:
        a = arms[s]
        row = {k: describe(a[k]) if a[k] else None for k in "ABC"}
        C = a["C"]
        for k in "AB":
            X = a[k]
            if not X or not C:
                continue
            if k == "B":   # B was handed C's slugs
                bys = {r["issue"]: r for r in X}
                pairs = [(c, bys[c["issue"]], 1.0) for c in C if c["issue"] in bys]
            else:
                S = emb(C) @ emb(X).T
                pairs, used_c, used_x = [], set(), set()
                for i, j in sorted(((i, j) for i in range(len(C)) for j in range(len(X))), key=lambda ij: -S[ij]):
                    if S[i, j] < match_min:
                        break
                    if i in used_c or j in used_x:
                        continue
                    used_c.add(i); used_x.add(j)
                    pairs.append((C[i], X[j], float(S[i, j])))
            same = sum(c["status"] == x["status"] for c, x, _ in pairs)
            first_1y = sum(1 for c, x, _ in pairs if _ym(c["first"]) and _ym(x["first"]) and abs(_ym(c["first"]) - _ym(x["first"])) <= 1)
            c_long = [c for c in C if c["status"] in ("still_open", "recurring") and c.get("_ev_first") and c["_ev_last"] - c["_ev_first"] >= 10]
            got = {id(c): x for c, x, _ in pairs}
            row[k] |= {"matched": len(pairs), "c_issues": len(C), "status_same": same, "first_within_1y": first_1y,
                       "c_long_open": len(c_long), "c_long_open_kept": sum(1 for c in c_long if id(c) in got),
                       "c_long_open_same": sum(1 for c in c_long if id(c) in got and got[id(c)]["status"] in ("still_open", "recurring"))}
            for c, x, sim in pairs:
                if c["status"] != x["status"]:
                    pairs_out.append({"s": s, "arm": k, "sim": round(sim, 2), "c": {kk: c[kk] for kk in ("issue", "first", "last", "status", "evidence", "desc")},
                                      "x": {kk: x[kk] for kk in ("issue", "first", "last", "status", "evidence", "desc")}})
        res[s] = row
    d = OUT / name / "L2"
    d.mkdir(parents=True, exist_ok=True)
    (d / "disagreements.json").write_text(json.dumps(pairs_out, indent=1))
    _write(res, name, match_min, ROOT / "reports" / "ablation_l2.md")
    return res


def _write(res: dict, name: str, match_min: float, path: Path) -> None:
    L = ["# Ablation: does L2 (\"what was never fixed?\") need long context?", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `hns ablation l2-report` (no model call). Run `{name}`.", "",
         "The same L2 task (merge a subject's complaints and requests into canonical issues, with first seen, last seen and status) ran three ways:", "",
         "- **A2. Chunked:** ~100K-token time slices with the same instructions, then a merge call over the slices' issue lines.",
         "- **B2. Vector RAG, handed C's issues:** for each issue, its ~16K tokens of most similar comments from *any* year (local bge-small-en-v1.5), from which Savant re-derives first seen, last seen and status. Generous: it gets the issue list for free.",
         "- **C. Full context:** the whole dossier in one call (the main run).", "",
         f"There's no ground truth for L2, so arms are compared with C. A2's issues are matched to C's by embedding similarity (cosine ≥ {match_min}, one-to-one); B2 keeps C's slugs. "
         "\"Evidence span\" is the time between the earliest and latest comment an issue cites, which can be checked; \"claimed span\" is what the model wrote.", "",
         "| Subject | Arm | Issues | still_open / recurring / faded / fixed | Claimed span (median y) | Evidence span (median y) | Open issues with ≥10 y of evidence | Matched to C | Same status as C | First seen within 1 y of C | C's long open issues kept as open |",
         "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
    for s, row in res.items():
        for k in "CAB":
            x = row.get(k)
            if not x:
                L.append(f"| {s} | {k} | pending | | | | | | | | |")
                continue
            m = x["mix"]
            extra = "| – | – | – | – |" if k == "C" else (
                f"| {x['matched']} of {x['c_issues']} | {x['status_same']} | {x['first_within_1y']} | {x['c_long_open_same']} of {x['c_long_open']} |")
            L.append(f"| {s} | {k} | {x['issues']} | {m['still_open']} / {m['recurring']} / {m['faded']} / {m['fixed']} | "
                     f"{x['span_claimed_median']} | {x['span_evidence_median']} | {x['open_10y_evidence']} {extra}")
    L += ["", "Status disagreements with C are listed in `runs/ablation/<run>/L2/disagreements.json` for the hand check.", ""]
    path.write_text("\n".join(L) + "\n")

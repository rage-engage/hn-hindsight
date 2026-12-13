"""L1 ablation: the same task on the same subjects, three ways (docs/LONG_CONTEXT.md §7).

A. chunked  The subject's L1 dossier, split by time into ~100K-token slices. One call per slice with the
            L1 instructions, then one merge call over the slices' output lines (map-reduce).
B. rag      For every prediction the full-context run kept, embed its comment text and retrieve the most
            similar LATER comments from the same dossier (bge-small-en-v1.5, local), up to ~16K tokens each.
            Savant judges each prediction from those comments only. Predictions are batched into ~100K-token
            calls. This arm is generous: it is handed the predictions and doesn't have to find them.
C. full     The existing L1 run (runs/longctx/<name>/L1).

Every arm's output goes through the same parser (longctx.parse) and the same timestamp rules (l1_report),
so the numbers are comparable. Outputs: runs/ablation/<name>/<arm>/<subject>/*.json (resumable).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from hns.config import RUNS
from hns.passes.longctx import DOSSIERS, L1_INSTRUCTIONS, OUT as LC_OUT, parse

OUT = RUNS / "ablation"
ABL_SUBJECTS = "vcs-migrations,cloud-hosting-costs,sqlite-everywhere,open-weight-models"
CHUNK_EST = 95_000          # est (o200k) tokens per slice, ~100K real
RAG_PER_PRED = 16_000       # est tokens of retrieved comments per prediction
RAG_CALL = 95_000           # est tokens per RAG call
MAP_MAX_TOKENS = 80_000
MERGE_MAX_TOKENS = 120_000

_SEC = re.compile(r"^## ([ABC])\. ")
_T = re.compile(r"^#T (\d+) \| (\d{4}-\d{2}-\d{2})")
_P = re.compile(r"^#P (\d+) \|")
_C = re.compile(r"^#C (\d+) \^?(\d*)\s*\| (\d{4}-\d{2}-\d{2}) \| ?(.*)$")


@dataclass
class Unit:
    sec: str
    date: str
    cid: int
    title: str                      # the #T line of its thread
    lines: list[str] = field(default_factory=list)

    @property
    def chars(self) -> int:
        return sum(len(x) + 1 for x in self.lines)

    def text(self) -> str:
        """The comment's own text (for embedding)."""
        head = next(x for x in self.lines if x.startswith("#C "))
        m = _C.match(head)
        rest = self.lines[self.lines.index(head) + 1:]
        return " ".join([m.group(4), *rest]).strip()


def load(name: str, sid: str) -> tuple[str, list[str], list[Unit], float]:
    """Dossier header, the three section header lines, its units, and est tokens per char."""
    p = DOSSIERS / name / "L1" / f"{sid}.txt"
    text = p.read_text()
    meta = json.loads(p.with_suffix(".json").read_text())
    header, secs, units = "", {}, []
    sec, title, pend = None, "", []
    for line in text.splitlines():
        if line.startswith("# Subject:"):
            header = line
        elif m := _SEC.match(line):
            sec, title, pend = m.group(1), "", []
            secs[sec] = line
        elif _T.match(line):
            title, pend = line, []
        elif _P.match(line):
            pend = [line]
        elif m := _C.match(line):
            units.append(Unit(sec, m.group(3), int(m.group(1)), title, [*pend, line]))
            pend = []
        elif line.strip() and units and sec:
            units[-1].lines.append(line)
    return header, [secs[k] for k in "ABC" if k in secs], units, meta["est_tokens"] / len(text)


def render(header: str, sec_lines: list[str], units: list[Unit]) -> str:
    out = [header, ""]
    for sl in sec_lines:
        k = sl[3]
        us = sorted((u for u in units if u.sec == k), key=lambda u: (u.date, u.cid))
        if not us:
            continue
        out += [sl, ""]
        last = None
        for u in us:
            if u.title and u.title != last:
                out.append(u.title)
                last = u.title
            out += u.lines
        out += ["", ""]
    return "\n".join(out)


def slices(units: list[Unit], tpc: float, target: int = CHUNK_EST) -> list[list[Unit]]:
    """Split by time (all sections together) into slices of about `target` est tokens."""
    us = sorted(units, key=lambda u: (u.date, u.cid))
    out, cur, n = [], [], 0
    for u in us:
        t = u.chars * tpc
        if cur and n + t > target:
            out.append(cur)
            cur, n = [], 0
        cur.append(u)
        n += t
    if cur:
        out.append(cur)
    return out


SLICE_NOTE = ("Note: this context is ONE TIME SLICE (part {k} of {n}, {d0} to {d1}) of the subject's history, "
              "not all of it. Apply the task below to this slice.\n\n")

MERGE_INSTRUCTIONS = """Above are the prediction lines extracted from {n} consecutive time slices of one subject's Hacker News history, oldest first. Each slice was judged only against the comments inside that slice.
Merge them into one final list in the same format, oldest first:
<comment id> | <verdict> | <outcome evidence ids> | <retrospective ids> | <claim in at most 15 words>
verdict: came_true | came_false | partly | unresolved | unclear | model_knowledge
- Drop duplicates. Keep each prediction's own comment id.
- If lines from a later slice show how an earlier prediction turned out, update its verdict and cite those comment ids as evidence. Use only ids that appear above.
- If you can only judge it from your own knowledge and nothing above shows the outcome, use model_knowledge and leave the evidence empty.
Then one final line:
CONSENSUS | <at most 40 words: how accurate HN's predictions about this subject were overall, and in which era it was most wrong>
No usernames. Plain text only."""

RAG_INSTRUCTIONS = """Above are predictions from Hacker News comments about one subject. Each is followed by the LATER Hacker News comments most similar to it, found by embedding search over the subject's full 20-year history.
Lines: #T = thread title, #P = parent comment snippet, #C <id> ^<parent> | <date> | <text>.

Task: judge each prediction against what HN itself later said, using only the retrieved comments.
Write one line per prediction, in the order given:
<prediction comment id> | <verdict> | <outcome evidence ids> | <retrospective ids> | <claim in at most 15 words>
verdict: came_true | came_false | partly | unresolved | unclear | model_knowledge
- outcome evidence ids: retrieved comment ids, dated AFTER the prediction, that show how it turned out. Separate with spaces.
- If you can only judge it from your own knowledge and nothing retrieved shows the outcome, use model_knowledge and leave the evidence empty.
- retrospective ids: retrieved comments that look back at this specific prediction, else empty.
No usernames. Plain text only."""


# Arm E: arm D with the judge allowed to reject a non-forecast. A's slices surface opinions and descriptions as
# "predictions", and the B/D prompt has no verdict for that, so it judges them anyway (hand check of D, Dec 12).
RAG_STRICT_INSTRUCTIONS = RAG_INSTRUCTIONS.replace(
    "verdict: came_true | came_false | partly | unresolved | unclear | model_knowledge",
    "verdict: came_true | came_false | partly | unresolved | unclear | model_knowledge | not_prediction\n"
    "- not_prediction: the comment makes no real, checkable claim about the future (an opinion, complaint, description, "
    "question or wish). Use it whenever that's the case; only real forecasts should be judged.")
RAG_ARMS = {"B": ("C", RAG_INSTRUCTIONS), "D": ("A", RAG_INSTRUCTIONS), "E": ("A", RAG_STRICT_INSTRUCTIONS)}


def _ids(units: list[Unit]) -> set[int]:
    ids = set()
    for u in units:
        for line in u.lines:
            if m := re.match(r"^#[CP] (\d+)", line):
                ids.add(int(m.group(1)))
        if m := re.match(r"^#T (\d+)", u.title or ""):
            ids.add(int(m.group(1)))
    return ids


def _keep_lines(text: str) -> str:
    """The parseable L1 lines of a slice's output (id lines and CONSENSUS), nothing else."""
    keep = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        head = re.sub(r"^#?[CP]?\s*", "", parts[0])
        if (head.isdigit() and len(parts) >= 5) or parts[0] == "CONSENSUS":
            keep.append(line.strip())
    return "\n".join(keep)


# ------------------------------------------------------------------ retrieval (arm B)

def _preds(name: str, sid: str, src: str, ok: set[int]) -> list[int]:
    """Prediction ids to retrieve for: C = the full-context run's (arm B), A = the chunked run's (arm D)."""
    import pyarrow.parquet as pq

    if src == "C":
        cids = [r["cid"] for r in pq.read_table(LC_OUT / name / "L1_predictions.parquet").to_pylist() if r["subject"] == sid]
    else:
        cids = [r["cid"] for r in json.loads((OUT / name / "A" / sid / "merge.json").read_text())["rows"] if "cid" in r]
    return list(dict.fromkeys(c for c in cids if c in ok))


def rag_blocks(name: str, sid: str, src: str = "C") -> list[tuple[int, str]]:
    """One block of text per prediction: the prediction, then its retrieved later comments."""
    import numpy as np
    from fastembed import TextEmbedding

    header, _, units, tpc = load(name, sid)
    by_id = {u.cid: u for u in units}
    preds = _preds(name, sid, src, set(by_id))
    cache = OUT / name / "B" / sid / "emb.npy"
    model = TextEmbedding("BAAI/bge-small-en-v1.5")
    if cache.exists():
        E = np.load(cache)
    else:
        E = np.array(list(model.embed([u.text()[:2000] for u in units], batch_size=64)), dtype=np.float32)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, E)
    Q = np.array(list(model.query_embed([by_id[c].text()[:2000] for c in preds])), dtype=np.float32)
    E /= np.linalg.norm(E, axis=1, keepdims=True)
    Q /= np.linalg.norm(Q, axis=1, keepdims=True)
    blocks = []
    for qi, cid in enumerate(preds):
        p = by_id[cid]
        sims = E @ Q[qi]
        order = np.argsort(-sims)
        got, n = [], 0
        for j in order:
            u = units[j]
            if u.cid == cid or (u.date, u.cid) <= (p.date, p.cid):
                continue
            t = u.chars * tpc
            if n + t > RAG_PER_PRED:
                break
            got.append(u)
            n += t
        lines = [f"### Prediction {cid}", p.title, *p.lines, "", "Retrieved later comments (most similar first):"]
        for u in got:
            lines += [u.title, *u.lines]
        blocks.append((cid, "\n".join(lines)))
    return blocks


def rag_batches(name: str, sid: str, src: str = "C") -> tuple[str, list[str]]:
    header, _, _, tpc = load(name, sid)
    blocks = rag_blocks(name, sid, src)
    out, cur, n = [], [], 0
    for _, b in blocks:
        t = len(b) * tpc
        if cur and n + t > RAG_CALL:
            out.append("\n\n".join(cur))
            cur, n = [], 0
        cur.append(b)
        n += t
    if cur:
        out.append("\n\n".join(cur))
    return header, out


# ------------------------------------------------------------------ calls

def plan(name: str, subjects: list[str]) -> dict:
    """Calls and est tokens per arm, without any model call (arm B counted from its retrieval budget)."""
    import pyarrow.parquet as pq

    rows = pq.read_table(LC_OUT / name / "L1_predictions.parquet").to_pylist()
    res = {}
    for sid in subjects:
        _, _, units, tpc = load(name, sid)
        sl = slices(units, tpc)
        n_pred = sum(1 for r in rows if r["subject"] == sid)
        a = OUT / name / "A" / sid / "merge.json"
        n_d = len(_preds(name, sid, "A", {u.cid for u in units})) if a.exists() else 0
        res[sid] = {"est_tokens": round(sum(u.chars for u in units) * tpc), "A_calls": len(sl) + 1,
                    "B_preds": n_pred, "B_calls": -(-n_pred * RAG_PER_PRED // RAG_CALL),
                    "D_preds": n_d, "D_calls": -(-n_d * RAG_PER_PRED // RAG_CALL)}
    return res


async def _call(http, text: str, instructions: str, max_tokens: int, label: str, window: str, effort: str):
    from hns.client import chat
    from hns.pack import TOKENS_PER_REAL, enc
    from hns.prompts.p1 import WINDOW_SYSTEM

    msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text},
            {"role": "user", "content": instructions}]
    est = int(len(enc().encode_ordinary(text)) / TOKENS_PER_REAL)
    return await chat(http, msgs, max_tokens=max_tokens, reasoning_effort=effort, cache_key=window,
                      est_prompt_tokens=est, meta={"pass": "ablation", "window": window, "label": label})


def _save(path: Path, obj: dict) -> None:
    from hns.passes.p1_discover import _write_atomic

    _write_atomic(path, obj | {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})


async def run_chunked(http, lim, name: str, sid: str, effort: str = "high") -> dict:
    import asyncio

    from hns.passes.p1_discover import _usage

    header, secs, units, tpc = load(name, sid)
    ids = _ids(units)
    sl = slices(units, tpc)
    d = OUT / name / "A" / sid

    async def one(k: int, us: list[Unit]):
        f = d / f"c{k:02d}.json"
        if f.exists():
            return json.loads(f.read_text())
        text = render(header, secs, us)
        note = SLICE_NOTE.format(k=k + 1, n=len(sl), d0=us[0].date, d1=us[-1].date)
        n = int(len(text) * tpc)
        await lim.acquire(n)
        try:
            r = await _call(http, text, note + L1_INSTRUCTIONS, MAP_MAX_TOKENS, "A-map", f"abl:A:{sid}:{k}", effort)
        finally:
            await lim.release(n)
        rows, rep = parse("L1", r.content or "", _ids(us))
        obj = {"k": k, "d0": us[0].date, "d1": us[-1].date, "usage": _usage(r), "parse": rep, "rows": rows,
               "raw": r.content}
        _save(f, obj)
        return obj

    maps = await asyncio.gather(*(one(k, us) for k, us in enumerate(sl)))
    f = d / "merge.json"
    if f.exists():
        return json.loads(f.read_text())
    body = [header, ""]
    for m in sorted(maps, key=lambda m: m["k"]):
        body += [f"## Slice {m['k'] + 1} of {len(sl)} ({m['d0']} to {m['d1']})", _keep_lines(m["raw"]), ""]
    text = "\n".join(body)
    n = int(len(text) * tpc)
    await lim.acquire(n)
    try:
        r = await _call(http, text, MERGE_INSTRUCTIONS.format(n=len(sl)), MERGE_MAX_TOKENS, "A-merge",
                        f"abl:A:{sid}:merge", effort)
    finally:
        await lim.release(n)
    rows, rep = parse("L1", r.content or "", ids)
    obj = {"slices": len(sl), "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
    _save(f, obj)
    return obj


async def run_rag(http, lim, name: str, sid: str, prepared: tuple[str, list[str]], effort: str = "high",
                  arm: str = "B") -> dict:
    """`prepared` is rag_batches(name, sid), computed before the event loop starts (embedding is CPU-bound)."""
    import asyncio

    from hns.passes.p1_discover import _usage

    _, _, units, tpc = load(name, sid)
    ids = _ids(units)
    d = OUT / name / arm / sid
    header, batches = prepared

    async def one(k: int, body: str):
        f = d / f"b{k:02d}.json"
        if f.exists():
            return json.loads(f.read_text())
        text = header + "\n\n" + body
        n = int(len(text) * tpc)
        await lim.acquire(n)
        try:
            r = await _call(http, text, RAG_ARMS[arm][1], MAP_MAX_TOKENS, f"{arm}-rag", f"abl:{arm}:{sid}:{k}", effort)
        finally:
            await lim.release(n)
        rows, rep = parse("L1", r.content or "", ids)
        obj = {"k": k, "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
        _save(f, obj)
        return obj

    outs = await asyncio.gather(*(one(k, b) for k, b in enumerate(batches)))
    return {"batches": len(batches), "rows": [r for o in outs for r in o["rows"]]}


# ------------------------------------------------------------------ scoring (no model call)

HEADLINE = ("came_true", "came_false", "partly")
DIR = {"came_true": 1, "partly": 0, "came_false": -1}


def _arm_rows(name: str, sid: str) -> dict[str, list[dict] | None]:
    """Raw prediction rows per arm; None when the arm hasn't finished for this subject."""
    c = LC_OUT / name / "L1" / f"{sid}.json"
    a = OUT / name / "A" / sid / "merge.json"
    rows = lambda f: [r for r in json.loads(f.read_text())["rows"] if "cid" in r]

    def rag(arm: str, src: str):
        d = OUT / name / arm / sid
        bs = sorted(d.glob("b[0-9]*.json")) if d.exists() else []
        nf = d / "batches.json"
        if bs and not nf.exists():
            nf.write_text(json.dumps({"n": len(rag_batches(name, sid, src)[1])}))  # embeddings are cached
        return [r for f in bs for r in rows(f)] if bs and len(bs) == json.loads(nf.read_text())["n"] else None

    return {"C": rows(c) if c.exists() else None,
            "A": rows(a) if a.exists() else None,
            "B": rag("B", "C"), "D": rag("D", "A"), "E": rag("E", "A")}


def _usage_sum(name: str, sid: str) -> dict:
    out = {}
    for arm, pat in (("A", f"A/{sid}/[cm]*.json"), ("B", f"B/{sid}/b[0-9]*.json"), ("D", f"D/{sid}/b[0-9]*.json"),
                     ("E", f"E/{sid}/b[0-9]*.json")):
        fs = list((OUT / name).glob(pat))
        us = [json.loads(f.read_text()).get("usage") or {} for f in fs]
        out[arm] = {"calls": len(fs), "in": sum(u.get("prompt_tokens") or 0 for u in us),
                    "out": sum(u.get("completion_tokens") or 0 for u in us)}
    c = LC_OUT / name / "L1" / f"{sid}.json"
    if c.exists():
        u = json.loads(c.read_text()).get("usage") or {}
        out["C"] = {"calls": 1, "in": u.get("prompt_tokens") or 0, "out": u.get("completion_tokens") or 0}
    return out


def score(name: str, subjects: list[str], min_days: int = 90) -> dict:
    """Apply the L1 rules to every arm, then compare. Writes reports/ablation.md."""
    import statistics as st

    from hns.config import ROOT
    from hns.guards import is_political
    from hns.l1_report import _lookup

    arms = {s: _arm_rows(name, s) for s in subjects}
    ids = {x for a in arms.values() for k in "ABCDE" if a[k] for r in a[k] for x in (r["cid"], *r["evidence"])}
    times, _, stories = _lookup(ids)
    audit_p = LC_OUT / name / "L1_audit.json"
    gold = {i["cid"]: i for i in json.loads(audit_p.read_text())["items"]} if audit_p.exists() else {}

    def judge(rows):
        out = {}
        for r in rows or []:
            if r["cid"] not in times or is_political(r["claim"]):
                continue
            t0 = times[r["cid"]]
            ev = [x for x in r["evidence"] if x in times and times[x] - t0 >= min_days * 86400]
            v = r["verdict"] if (r["verdict"] not in HEADLINE or ev) else "too_soon"
            gap = (max(times[x] for x in ev) - t0) / 86400 / 365.25 if ev and v in HEADLINE else None
            out[r["cid"]] = {"v": v, "ev": ev, "gap": gap, "claim": r["claim"], "t": t0,
                             "title_only": bool(ev) and all(x in stories for x in ev)}
        return out

    res, examples = {}, []
    for s in subjects:
        a = arms[s]
        J = {k: judge(a[k]) if a[k] is not None else None for k in "ABCDE"}
        row = {"usage": _usage_sum(name, s)}
        for k in "ABCDE":
            if J[k] is None:
                row[k] = None
                continue
            jd = {c: x for c, x in J[k].items() if x["v"] in HEADLINE}
            gaps = [x["gap"] for x in jd.values()]
            row[k] = {"returned": len(J[k]), "judged": len(jd),
                      "gap_median": round(st.median(gaps), 1) if gaps else None,
                      "ge5y": sum(g >= 5 for g in gaps), "model_knowledge": sum(x["v"] == "model_knowledge" for x in J[k].values()),
                      "unresolved": sum(x["v"] in ("unresolved", "unclear") for x in J[k].values()),
                      "too_soon": sum(x["v"] == "too_soon" for x in J[k].values()),
                      "rejected": sum(x["v"] == "not_prediction" for x in J[k].values()),
                      "mix": {v: sum(1 for x in jd.values() if x["v"] == v) for v in HEADLINE}}
        if J["C"] is not None:
            cj = {c: x for c, x in J["C"].items() if x["v"] in HEADLINE}
            for k in "ABDE":
                if J[k] is None:
                    continue
                kj = {c: x for c, x in J[k].items() if x["v"] in HEADLINE}
                both = set(cj) & set(kj)
                row[k] |= {"of_full_judged": len(both), "full_judged": len(cj),
                           "same_direction": sum(DIR[cj[c]["v"]] == DIR[kj[c]["v"]] for c in both),
                           "full_long_5y": sum(1 for c in cj if cj[c]["gap"] >= 5),
                           "full_long_5y_kept": sum(1 for c in cj if cj[c]["gap"] >= 5 and c in kj),
                           "only_here": len(set(kj) - set(cj)),
                           "c_false": sum(1 for c in both if cj[c]["v"] == "came_false"),
                           "c_false_same": sum(1 for c in both if cj[c]["v"] == "came_false" and kj[c]["v"] == "came_false"),
                           "c_true": sum(1 for c in both if cj[c]["v"] == "came_true"),
                           "c_true_same": sum(1 for c in both if cj[c]["v"] == "came_true" and kj[c]["v"] == "came_true")}
                g = [c for c in cj if c in gold and gold[c]["audit"] == "supported"]
                row[k] |= {"gold": len(g), "gold_judged_same": sum(1 for c in g if c in kj and DIR[kj[c]["v"]] == DIR[cj[c]["v"]])}
            if J["A"] is not None:
                for c, x in sorted(cj.items(), key=lambda kv: -kv[1]["gap"]):
                    ax = J["A"].get(c)
                    if x["gap"] >= 5 and not x["title_only"] and (ax is None or ax["v"] not in HEADLINE):
                        examples.append({"s": s, "cid": c, "claim": x["claim"], "v": x["v"], "ev": x["ev"], "gap": x["gap"],
                                         "t": x["t"], "a": None if ax is None else ax["v"],
                                         "b": (J["B"] or {}).get(c, {}).get("v") if J["B"] is not None else None,
                                         "d": (J["D"] or {}).get(c, {}).get("v") if J["D"] is not None else None,
                                         "e": (J["E"] or {}).get(c, {}).get("v") if J["E"] is not None else None})
                        break
        res[s] = row
    _write_ablation(res, examples, name, min_days, ROOT / "reports" / "ablation.md")
    return res


def _write_ablation(res: dict, examples: list[dict], name: str, min_days: int, path: Path) -> None:
    link = lambda i: f"[{i}](https://news.ycombinator.com/item?id={i})"
    yr = lambda ts: datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m")
    L = ["# Ablation: does L1 need long context?", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `hns ablation report` (no model call). Run `{name}`.", "",
         "The same L1 task (find the predictions in a subject's history, judge each against what HN said later, and cite "
         "the later comments) ran three ways on the same subjects, with the same model, effort and output format:", "",
         "- **A. Chunked:** the subject's dossier split by time into ~100K-token slices, one call per slice, then a merge call over the slices' output lines (map-reduce).",
         "- **B. Vector RAG:** each prediction that the full-context run found is embedded (bge-small-en-v1.5, local), and its most similar *later* comments from the same dossier are retrieved, ~16K tokens per prediction. Savant judges it from those alone. This arm is generous: it's handed the predictions and doesn't have to find them.",
         "- **D. Chunked finds, RAG judges:** the predictions arm A found (its merged list), each judged the same way as B, from its ~16K tokens of most similar later comments. This is the strongest short-context pipeline we built: nothing in it is handed over from the full-context run.",
         "- **E. Same as D, but the judge may reject:** D's prompt (like B's) has no verdict for \"this isn't a forecast\", so it judged everything A surfaced. E adds `not_prediction`. Everything else is identical to D.",
         "- **C. Full context:** the whole dossier in one call (the main run).", "",
         f"Every arm goes through the same rules: evidence must exist and be at least {min_days} days after the prediction. Politics is filtered out.", ""]
    L += ["## Per subject", "",
          "| Subject | Arm | Calls | Input tok | Judged | Median gap (y) | Judged ≥5 y | Of C's judged | Same direction as C | C's ≥5 y calls kept | Only in this arm | Audited gold kept |",
          "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    tot = {k: {"judged": 0, "ge5y": 0, "both": 0, "same": 0, "c_long": 0, "c_long_kept": 0, "gold": 0, "gold_same": 0} for k in "ABCDE"}
    for s, row in res.items():
        for k in "CABDE":
            x = row.get(k)
            if not x:
                L.append(f"| {s} | {k} | – | – | pending | | | | | | | |")
                continue
            u = row["usage"].get(k, {})
            extra = ("| – | – | – | – | – |" if k == "C" else
                     f"| {x['of_full_judged']} of {x['full_judged']} | {x['same_direction']} | {x['full_long_5y_kept']} of {x['full_long_5y']} | {x['only_here']} | {x['gold_judged_same']} of {x['gold']} |")
            L.append(f"| {s} | {k} | {u.get('calls', '–')} | {u.get('in', 0) / 1e6:.2f}M | {x['judged']} | {x['gap_median'] if x['gap_median'] is not None else '–'} | {x['ge5y']} {extra}")
            t = tot[k]
            t["judged"] += x["judged"]
            t["ge5y"] += x["ge5y"]
            if k != "C":
                t["both"] += x["of_full_judged"]; t["same"] += x["same_direction"]
                t["c_long"] += x["full_long_5y"]; t["c_long_kept"] += x["full_long_5y_kept"]
                t["gold"] += x["gold"]; t["gold_same"] += x["gold_judged_same"]
    L += ["", "## Totals", "", "| Arm | Judged | Judged with evidence ≥5 years later | C's ≥5-year calls this arm also settled | Audited-supported calls this arm also got right |", "|---|---:|---:|---:|---:|"]
    for k, nm in (("C", "C. Full context"), ("A", "A. Chunked"), ("B", "B. Vector RAG (handed C's predictions)"),
                  ("D", "D. Chunked finds, RAG judges"), ("E", "E. Chunked finds, RAG judges, may reject")):
        t = tot[k]
        if not any(row.get(k) for row in res.values()):
            L.append(f"| {nm} | pending | | | |")
            continue
        if k == "C":
            L.append(f"| {nm} | {t['judged']} | {t['ge5y']} | – | – |")
        else:
            L.append(f"| {nm} | {t['judged']} | {t['ge5y']} | {t['c_long_kept']} of {t['c_long']} | {t['gold_same']} of {t['gold']} |")
    L += ["", "## Verdict mix", "",
          "Share of each arm's judged verdicts, and, on the predictions both C and the arm judged, how often the arm agreed with C's `came_true` and `came_false`.", "",
          "| Arm | came_true | partly | came_false | Rejected as not a forecast | Agrees with C's came_true | Agrees with C's came_false |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    for k, nm in (("C", "C. Full context"), ("A", "A. Chunked"), ("B", "B. Vector RAG"), ("D", "D. Chunked + RAG"), ("E", "E. Chunked + RAG, may reject")):
        xs = [row[k] for row in res.values() if row.get(k)]
        if not xs:
            continue
        m = {v: sum(x["mix"][v] for x in xs) for v in HEADLINE}
        n = sum(m.values()) or 1
        pct = lambda v: f"{100 * m[v] / n:.0f}%"
        agree = "| – | –" if k == "C" else (
            f"| {sum(x['c_true_same'] for x in xs)} of {sum(x['c_true'] for x in xs)} "
            f"| {sum(x['c_false_same'] for x in xs)} of {sum(x['c_false'] for x in xs)}")
        rej = sum(x["rejected"] for x in xs)
        L.append(f"| {nm} | {pct('came_true')} | {pct('partly')} | {pct('came_false')} | {rej if k == 'E' else '–'} {agree} |")
    if examples:
        L += ["", "## What chunking missed", "",
              "For each subject, this is C's longest-range settled prediction (comment evidence, not titles) that the chunked arm didn't settle.", "",
              "| Subject | Prediction | Claim (Savant's paraphrase) | Full context | Chunked | RAG | Chunked+RAG (D) | D, may reject (E) | Settled by |", "|---|---|---|---|---|---|---|---|---|"]
        for e in examples:
            L.append(f"| {e['s']} | {yr(e['t'])}, {link(e['cid'])} | {e['claim']} | {e['v']} ({e['gap']:.0f} y later) | "
                     f"{e['a'] or 'not found'} | {e['b'] or '–'} | {e.get('d') or ('not found' if e['a'] is None else '–')} | {e.get('e') or ('not found' if e['a'] is None else '–')} | {', '.join(link(x) for x in e['ev'][:3])} |")
    L += ["", "## Caveats", "",
          "- Four subjects; this is a pilot-sized comparison, not a benchmark.",
          "- C is the reference for \"same direction\", and C isn't always right: the hand audit found 26 of 40 C verdicts fully supported. The audited-gold column uses only those.",
          "- B is given C's predictions, so B's \"judged\" can't exceed C's set. What it measures is whether retrieval finds the evidence.",
          "- D can only settle predictions that A's slices surfaced; \"C's ≥5-year calls kept\" for D is capped by A's recall of C's predictions."]
    path.write_text("\n".join(L) + "\n")

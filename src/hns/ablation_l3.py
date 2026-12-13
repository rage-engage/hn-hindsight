"""L3 ablation: does "when did HN change its mind?" need long context?

The same L3 task (phases of HN's consensus about a subject, and the flips between them) runs:
- A3. Chunked: ~100K-token time slices with the same instructions, then a merge call over the slices' PHASE/FLIP lines.
- C.  Full context: the main run (runs/longctx/<name>/L3).
The stress test (stress_report, below) adds a rerun of C and two ~100K reads of the whole history: a random sample (S) and a search-picked one (R).

No ground truth exists, so scoring compares A3 to C (flips matched by date within a year and by direction) and
lists the disagreements for a hand check. Same model, effort, output format and parse as the main run.
"""

from __future__ import annotations

import json
import statistics as st
from datetime import datetime, timezone
from pathlib import Path

from hns.ablation import CHUNK_EST, MAP_MAX_TOKENS, MERGE_MAX_TOKENS, _call, _ids, _save, slices
from hns.ablation_l2 import load, render
from hns.config import ROOT, RUNS
from hns.passes.longctx import L3_INSTRUCTIONS, OUT as LC_OUT, parse

OUT = RUNS / "ablation"
L3_SUBJECTS = "ai-coding-assistants,cloud-hosting-costs,css-frameworks,privacy-messengers,vcs-migrations,web-servers"
STANCE = {"enthusiastic": 2, "positive": 1, "mixed": 0, "skeptical": -1, "negative": -2, "dismissive": -3}

SLICE_NOTE = ("Note: this context is ONE TIME SLICE (part {k} of {n}, {d0} to {d1}) of the subject's history, not the "
              "whole of it. Describe the phases and flips within this slice only.\n\n")

MERGE_INSTRUCTIONS = """Above are the PHASE and FLIP lines extracted from {n} consecutive time slices of what Hacker News said about one subject, oldest first. Each slice was read on its own, so phases are cut at slice edges and a flip between slices was not visible to either slice.

Task: merge them into the phases of HN's consensus across the whole history, and the reversal points between them.
Write one line per phase, in order:
PHASE | <start YYYY-MM> | <end YYYY-MM> | <stance: enthusiastic|positive|mixed|skeptical|negative|dismissive> | <evidence ids> | <at most 20 words on the dominant view>
Then one line per reversal between phases:
FLIP | <YYYY-MM> | <from stance> > <to stance> | <trigger: thread or comment ids> | <at most 25 words: what changed and which arguments moved>
Use 3-8 evidence ids per line, only ids that appear above. No usernames. Plain text only."""


def _keep(text: str) -> str:
    return "\n".join(l.strip() for l in (text or "").splitlines() if l.strip().startswith(("PHASE", "FLIP")))


def plan(name: str, subjects: list[str]) -> dict:
    res = {}
    for sid in subjects:
        _, units, tpc, _ = load(name, sid, "L3")
        res[sid] = {"est_tokens": round(sum(u.chars for u in units) * tpc), "A_calls": len(slices(units, tpc)) + 1}
    return res


async def run_chunked(http, lim, name: str, sid: str, effort: str = "high") -> dict:
    import asyncio

    from hns.passes.p1_discover import _usage

    head, units, tpc, end = load(name, sid, "L3")
    ids = _ids(units)
    sl = slices(units, tpc, CHUNK_EST)
    d = OUT / name / "L3" / "A" / sid

    async def one(k: int, us):
        f = d / f"c{k:02d}.json"
        if f.exists():
            return json.loads(f.read_text())
        text = render(head, us)
        note = SLICE_NOTE.format(k=k + 1, n=len(sl), d0=us[0].date, d1=us[-1].date)
        n = int(len(text) * tpc)
        await lim.acquire(n)
        try:
            r = await _call(http, text, note + L3_INSTRUCTIONS, MAP_MAX_TOKENS, "L3A-map", f"abl:L3A:{sid}:{k}", effort)
        finally:
            await lim.release(n)
        rows, rep = parse("L3", r.content or "", _ids(us))
        obj = {"k": k, "d0": us[0].date, "d1": us[-1].date, "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
        _save(f, obj)
        return obj

    maps = await asyncio.gather(*(one(k, us) for k, us in enumerate(sl)))
    f = d / "merge.json"
    if f.exists():
        return json.loads(f.read_text())
    body = [head.splitlines()[0], ""]
    for m in sorted(maps, key=lambda m: m["k"]):
        body += [f"## Slice {m['k'] + 1} of {len(sl)} ({m['d0']} to {m['d1']})", _keep(m["raw"]), ""]
    text = "\n".join(body)
    n = int(len(text) * tpc)
    await lim.acquire(n)
    try:
        r = await _call(http, text, MERGE_INSTRUCTIONS.format(n=len(sl)), MERGE_MAX_TOKENS, "L3A-merge", f"abl:L3A:{sid}:merge", effort)
    finally:
        await lim.release(n)
    rows, rep = parse("L3", r.content or "", ids)
    obj = {"slices": len(sl), "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
    _save(f, obj)
    return obj


def _ym(s: str) -> float | None:
    try:
        return int(s[:4]) + (int(s[5:7]) - 1) / 12
    except (ValueError, TypeError, IndexError):
        return None


def _dir(change: str) -> int:
    a, _, b = (change or "").partition(">")
    sa, sb = STANCE.get(a.strip()), STANCE.get(b.strip())
    return 0 if sa is None or sb is None else (sb > sa) - (sb < sa)


def _match(C: list[dict], A: list[dict], w: float, shift: float = 0.0) -> int:
    used, m = set(), 0
    for x in sorted(C, key=lambda r: _ym(r["when"])):
        best = None
        for j, y in enumerate(A):
            if j in used or _dir(x["change"]) != _dir(y["change"]):
                continue
            dt = abs(_ym(x["when"]) - (_ym(y["when"]) + shift))
            if dt <= w and (best is None or dt < best[0]):
                best = (dt, j)
        if best:
            used.add(best[1]); m += 1
    return m


def _lasting(fl: list[dict], end: float = 2026.95) -> list[float]:
    """Years each flip's new stance held before the next flip (or the end of the history)."""
    ts = sorted(_ym(r["when"]) for r in fl)
    return [(ts[i + 1] if i + 1 < len(ts) else end) - t for i, t in enumerate(ts)]


def extras(name: str, subjects: list[str], seed: int = 1, draws: int = 200) -> dict:
    """Is A3's recall above chance, and do its flips last? Deterministic, no model call."""
    import random

    def flips(path: Path):
        return sorted([r for r in json.loads(path.read_text())["rows"] if "flip" in r and _ym(r["when"]) is not None],
                      key=lambda r: _ym(r["when"]))
    pairs = []
    for sid in subjects:
        pa = OUT / name / "L3" / "A" / sid / "merge.json"
        if pa.exists():
            pairs.append((flips(LC_OUT / name / "L3" / f"{sid}.json"), flips(pa)))
    if not pairs:
        return {}
    rnd = random.Random(seed)
    out = {"subjects": len(pairs), "c_flips": sum(len(c) for c, _ in pairs), "a_flips": sum(len(a) for _, a in pairs)}
    for w in (1.0, 0.25):
        real = sum(_match(c, a, w) for c, a in pairs)
        base = sorted(sum(_match(c, a, w, rnd.uniform(-4, 4)) for c, a in pairs) for _ in range(draws))
        out[f"matched_{w:g}y"] = real
        out[f"chance_{w:g}y"] = base[len(base) // 2]
    for k, idx in (("c", 0), ("a", 1)):
        d = [x for p in pairs for x in _lasting(p[idx])]
        out[f"{k}_hold_median_y"] = round(st.median(d), 2)
        out[f"{k}_reversed_6mo"] = round(sum(x < 0.5 for x in d) / len(d), 2)
    kept = []
    m = 0
    for c, a in pairs:
        hold = _lasting(a)
        keep = [f for f, h in zip(a, hold) if h >= 1.0]
        kept += keep
        m += _match(c, keep, 0.25)
    out |= {"a_lasting_flips": len(kept), "a_lasting_matched_0.25y": m}
    return out


def score(name: str, subjects: list[str], window_y: float = 1.0) -> dict:
    res, pairs = {}, []
    for sid in subjects:
        c = LC_OUT / name / "L3" / f"{sid}.json"
        a = OUT / name / "L3" / "A" / sid / "merge.json"
        C = json.loads(c.read_text())["rows"] if c.exists() else None
        A = json.loads(a.read_text())["rows"] if a.exists() else None
        row = {}
        for k, X in (("C", C), ("A", A)):
            if X is None:
                row[k] = None
                continue
            ph = [r for r in X if "phase" in r]
            fl = [r for r in X if "flip" in r and _ym(r["when"]) is not None]
            row[k] = {"phases": len(ph), "flips": len(fl),
                      "phase_len_median": round(st.median([(_ym(r["end"]) or 0) - (_ym(r["start"]) or 0) for r in ph]), 1) if ph else None}
        if C is not None and A is not None:
            cf = [r for r in C if "flip" in r and _ym(r["when"]) is not None]
            af = [r for r in A if "flip" in r and _ym(r["when"]) is not None]
            used, matched = set(), []
            for x in sorted(cf, key=lambda r: _ym(r["when"])):
                best = None
                for j, y in enumerate(af):
                    if j in used or _dir(x["change"]) != _dir(y["change"]):
                        continue
                    dt = abs(_ym(x["when"]) - _ym(y["when"]))
                    if dt <= window_y and (best is None or dt < best[0]):
                        best = (dt, j)
                if best:
                    used.add(best[1]); matched.append((x, af[best[1]]))
                else:
                    pairs.append({"s": sid, "kind": "missed_by_chunked", "c": {k: x[k] for k in ("when", "change", "what", "trigger")}})
            for j, y in enumerate(af):
                if j not in used:
                    pairs.append({"s": sid, "kind": "only_chunked", "a": {k: y[k] for k in ("when", "change", "what", "trigger")}})
            row["A"] |= {"c_flips": len(cf), "matched": len(matched)}
        res[sid] = row
    d = OUT / name / "L3"
    d.mkdir(parents=True, exist_ok=True)
    (d / "disagreements.json").write_text(json.dumps(pairs, indent=1))
    ex = extras(name, subjects)
    res["_extras"] = ex
    _write(res, name, window_y, ROOT / "reports" / "ablation_l3.md", ex)
    return res


def _write(res: dict, name: str, window_y: float, path: Path, ex: dict | None = None) -> None:
    L = ["# Ablation: does L3 (\"when did HN change its mind?\") need long context?", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `hns ablation l3-report` (no model call). Run `{name}`.", "",
         "The same L3 task (the phases of HN's consensus about a subject, and the flips between them) ran two ways:", "",
         "- **A3. Chunked:** ~100K-token time slices with the same instructions, then a merge call over the slices' PHASE and FLIP lines.",
         "- **C. Full context:** the whole dossier, every quarter's top threads from 2006 to 2026, in one call (the main run).", "",
         "**Update (Dec 13): see [ablation_l3_stress.md](ablation_l3_stress.md).** It adds 6 bigger subjects, a rerun of full context, and two 100K reads of the whole history (a random sample and a search-picked one). Those 100K reads did as well as full context, so the conclusion below is about time-chunking, not context length. "
         f"A flip counts as matched when A3 has a flip in the same direction (toward more positive or more negative) within {window_y:g} year of C's.", "",
         "| Subject | C phases | C flips | A3 phases | A3 flips | C's flips A3 also found | A3 flips C didn't have |",
         "|---|---:|---:|---:|---:|---:|---:|"]
    tot = {"cf": 0, "m": 0, "af": 0}
    for s, row in res.items():
        if s.startswith("_"):
            continue
        c, a = row.get("C"), row.get("A")
        if not c or not a:
            L.append(f"| {s} | {c['phases'] if c else '–'} | {c['flips'] if c else '–'} | pending | | | |")
            continue
        L.append(f"| {s} | {c['phases']} | {c['flips']} | {a['phases']} | {a['flips']} | {a['matched']} of {a['c_flips']} | {a['flips'] - a['matched']} |")
        tot["cf"] += a["c_flips"]; tot["m"] += a["matched"]; tot["af"] += a["flips"]
    L += [f"| **All** | | {tot['cf']} | | {tot['af']} | **{tot['m']} of {tot['cf']}** | {tot['af'] - tot['m']} |", "",
          "Unmatched flips on both sides are in `runs/ablation/<run>/L3/disagreements.json` for the hand check.", ""]
    if ex:
        L += ["## Is that recall real, and do the flips last?", "",
              f"A3 reports far more flips than C, so some matches could be luck. We shifted A3's flips by a random offset (±4 years, 200 draws) to get a chance baseline.", "",
              "| Window | C's flips matched by A3 | By chance (median of 200 shuffles) |", "|---|---:|---:|",
              f"| ±1 year | {ex['matched_1y']} of {ex['c_flips']} | {ex['chance_1y']} |",
              f"| ±3 months | {ex['matched_0.25y']} of {ex['c_flips']} | {ex['chance_0.25y']} |", "",
              "So chunking does find the moments full context marks. But how long does each flip's new stance hold before the next flip?", "",
              "| Arm | Flips | Median years until the next flip | Reversed within 6 months |", "|---|---:|---:|---:|",
              f"| C. Full context | {ex['c_flips']} | {ex['c_hold_median_y']} | {round(100 * ex['c_reversed_6mo'])}% |",
              f"| A3. Chunked | {ex['a_flips']} | {ex['a_hold_median_y']} | {round(100 * ex['a_reversed_6mo'])}% |", "",
              f"Most chunked flips are short swings. The obvious fix for a pipeline is to keep only flips whose new stance held a year or more. That leaves {ex['a_lasting_flips']} flips, and only **{ex['a_lasting_matched_0.25y']} of C's {ex['c_flips']}** are among them (±3 months). "
              "A filter can't recover the 20-year shape, because which shifts lasted is only visible across the whole history. One read of the whole history provides that; the stress test shows a 100K sample of it does too.", "",
              "Caveat: C isn't ground truth. Its phases are coarse by design, and a reader could prefer the finer-grained view. What chunking can't produce is the coarse view itself.", ""]
    path.write_text("\n".join(L) + "\n")


# ------------------------------------------------------------------ stress test (Dec 13): is the L3 win real?
# Three more arms on the same L3 task, same instructions and parse:
#   C2. Full context again (same prompt, a second sample): how much does the long read vary between runs?
#   S.  The whole 2006-2026 history thinned to ~100K tokens: a random sample of comments, evenly from every quarter.
#   R.  The same ~100K budget, but per quarter the comments most similar (bge-small) to the subject and opinions about it.
# S and R ask: does the task need 3M tokens, or just all 20 years at a resolution a 128K model can hold?

BIG_SUBJECTS = "language-shootouts,bsd-vs-linux,functional-programming,editor-wars,javascript-framework-churn,nosql-vs-sql"
SQUEEZE_EST = 95_000          # est tokens, ~100K real, as for the chunked slices
SQUEEZE_SEED = 20261213
SQUEEZE_NOTE = {
    "S": ("Note: so that it fits in a 100K-token context, this is a random sample of those comments, about 1 in {r}, "
          "drawn evenly from every quarter. Threads, dates and ids are unchanged.\n\n"),
    "R": ("Note: so that it fits in a 100K-token context, this keeps about 1 in {r} of those comments: in every quarter, "
          "the ones most similar (by embedding search) to the subject and to opinions about it. Threads, dates and ids are unchanged.\n\n"),
}


def _quarter(d: str) -> str:
    return f"{d[:4]}Q{(int(d[5:7]) - 1) // 3 + 1}"


def _query(head: str) -> str:
    first = head.splitlines()[0].removeprefix("# Subject:").strip()
    name, _, ents = first.partition(" — entities:")
    names = [e.split("(")[0].strip() for e in ents.split(";") if e.strip()]
    return f"What Hacker News commenters think of {name} ({', '.join(names)}): praise, criticism, enthusiasm, skepticism, switching, changing their minds."


def embed_scores(name: str, sid: str):
    """Cosine similarity of each L3 dossier comment (its first 300 characters, for speed on CPU) to the subject's opinion query."""
    import numpy as np
    from fastembed import TextEmbedding

    head, units, _, _ = load(name, sid, "L3")
    cache = OUT / name / "L3" / "R" / sid / "emb.npy"
    model = TextEmbedding("BAAI/bge-small-en-v1.5")
    if cache.exists():
        E = np.load(cache)
    else:
        E = np.array(list(model.embed([u.text()[:300] for u in units], batch_size=256)), dtype=np.float32)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.save(cache, E)
    q = np.array(list(model.query_embed([_query(head)])), dtype=np.float32)[0]
    E = E / np.linalg.norm(E, axis=1, keepdims=True)
    return E @ (q / np.linalg.norm(q))


def squeeze(name: str, sid: str, mode: str, budget: int = SQUEEZE_EST) -> tuple[str, list, float, int]:
    """Head, the kept units, est tokens per char, and the thinning ratio (1 in r). Deterministic."""
    import random
    from collections import defaultdict

    head, units, tpc, _ = load(name, sid, "L3")
    total = sum(u.chars for u in units) * tpc
    p = min(1.0, (budget - len(head) * tpc) / total)
    by_q = defaultdict(list)
    for i, u in enumerate(units):
        by_q[_quarter(u.date)].append(i)
    scores = embed_scores(name, sid) if mode == "R" else None
    rnd = random.Random(f"{SQUEEZE_SEED + (1 if mode == 'S2' else 0)}:{sid}")
    keep = []
    for _, idx in sorted(by_q.items()):
        cap = sum(units[i].chars for i in idx) * tpc * p
        order = list(idx)
        if mode in ("S", "S2"):
            rnd.shuffle(order)
        else:
            order.sort(key=lambda i: -scores[i])
        n = 0.0
        for i in order:
            t = units[i].chars * tpc
            if n and n + t > cap:
                continue
            keep.append(units[i])
            n += t
    return head, keep, tpc, round(1 / p)


def prep_squeeze(name: str, sid: str, mode: str) -> dict:
    """Write the squeezed context to disk (so the run step needs no embedding model)."""
    head, keep, tpc, r = squeeze(name, sid, mode)
    d = OUT / name / "L3" / mode / sid
    d.mkdir(parents=True, exist_ok=True)
    text = render(head, keep)
    (d / "context.txt").write_text(text)
    info = {"ratio": r, "comments": len(keep), "est_tokens": round(len(text) * tpc), "ids": sorted(_ids(keep))}
    (d / "context.json").write_text(json.dumps(info))
    return {k: v for k, v in info.items() if k != "ids"}


async def run_squeezed(http, lim, name: str, sid: str, mode: str, effort: str = "high") -> dict:
    from hns.passes.p1_discover import _usage

    d = OUT / name / "L3" / mode / sid
    f = d / "out.json"
    if f.exists():
        return json.loads(f.read_text())
    text = (d / "context.txt").read_text()
    info = json.loads((d / "context.json").read_text())
    n = info["est_tokens"]
    await lim.acquire(n)
    try:
        r = await _call(http, text, SQUEEZE_NOTE[mode[0]].format(r=info["ratio"]) + L3_INSTRUCTIONS, MAP_MAX_TOKENS,
                        f"L3{mode}", f"abl:L3{mode}:{sid}", effort)
    finally:
        await lim.release(n)
    rows, rep = parse("L3", r.content or "", set(info["ids"]))
    obj = {"mode": mode, "ratio": info["ratio"], "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
    _save(f, obj)
    return obj


async def run_repeat(http, lim, name: str, sid: str, effort: str = "high") -> dict:
    """C2: the main run's exact prompt again (same cache key, so the prefix is cached), saved apart from it."""
    import re

    from hns.passes.longctx import DOSSIERS, suspect
    from hns.passes.p1_discover import _usage

    f = OUT / name / "L3" / "C2" / f"{sid}.json"
    if f.exists():
        return json.loads(f.read_text())
    path = DOSSIERS / name / "L3" / f"{sid}.txt"
    text = path.read_text()
    n = int(json.loads(path.with_suffix(".json").read_text())["est_tokens"])
    ids = {int(x) for x in re.findall(r"^#[CTP] (\d+)", text, re.M)}
    await lim.acquire(n)
    try:
        r = await _call(http, text, L3_INSTRUCTIONS, 200_000, "L3C2", f"{name}:L3:{sid}", effort)
    finally:
        await lim.release(n)
    rows, rep = parse("L3", r.content or "", ids)
    obj = {"subject": sid, "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
    if why := suspect(obj):
        _save(f.parent / "_suspect" / f"{sid}.json", obj | {"suspect": why})
        raise RuntimeError(f"suspect output: {why}")
    _save(f, obj)
    return obj


ARM_LABEL = {
    "C2": "C2. Full context, run again",
    "A": "A3. Chunked: ~100K time slices + merge",
    "S": "S. Whole history, random 1-in-N sample to ~100K",
    "R": "R. Whole history, search-picked to ~100K",
}


def _arm_path(name: str, arm: str, sid: str) -> Path:
    base = OUT / name / "L3"
    return {"C": LC_OUT / name / "L3" / f"{sid}.json", "C2": base / "C2" / f"{sid}.json", "A": base / "A" / sid / "merge.json",
            "S": base / "S" / sid / "out.json", "S2": base / "S2" / sid / "out.json", "R": base / "R" / sid / "out.json"}[arm]


def _flips(path: Path) -> list[dict]:
    rows = json.loads(path.read_text())["rows"]
    return sorted([r for r in rows if "flip" in r and _ym(r["when"]) is not None], key=lambda r: _ym(r["when"]))


def compare(pairs: list[tuple[list, list]], seed: int = 1, draws: int = 200) -> dict:
    """C's flips vs another arm's: recall by date and direction (with a shuffled-date chance baseline) and how long flips hold."""
    import random

    rnd = random.Random(seed)
    out = {"subjects": len(pairs), "c_flips": sum(len(c) for c, _ in pairs), "x_flips": sum(len(x) for _, x in pairs)}
    for w in (1.0, 0.25):
        out[f"matched_{w:g}y"] = sum(_match(c, x, w) for c, x in pairs)
        base = sorted(sum(_match(c, x, w, rnd.uniform(-4, 4)) for c, x in pairs) for _ in range(draws))
        out[f"chance_{w:g}y"] = base[len(base) // 2]
    for k, idx in (("c", 0), ("x", 1)):
        d = [h for p in pairs for h in _lasting(p[idx])]
        out[f"{k}_hold_median_y"] = round(st.median(d), 2) if d else None
        out[f"{k}_reversed_6mo"] = round(sum(h < 0.5 for h in d) / len(d), 2) if d else None
    kept = [(c, [f for f, h in zip(x, _lasting(x)) if h >= 1.0]) for c, x in pairs]
    out["x_lasting"] = sum(len(k) for _, k in kept)
    out["x_lasting_matched_0.25y"] = sum(_match(c, k, 0.25) for c, k in kept)
    return out


def stress(name: str, groups: dict[str, list[str]]) -> dict:
    res = {}
    for g, subs in groups.items():
        cf = [_flips(LC_OUT / name / "L3" / f"{s}.json") for s in subs]
        hold = [h for c in cf for h in _lasting(c)]
        res[g] = {"_C": {"of": len(subs), "flips": sum(map(len, cf)), "hold": round(st.median(hold), 2),
                         "rev": round(sum(h < 0.5 for h in hold) / len(hold), 2)}}
        for arm in ("C2", "A", "S", "R"):
            pairs = [(_flips(LC_OUT / name / "L3" / f"{s}.json"), _flips(_arm_path(name, arm, s)))
                     for s in subs if _arm_path(name, arm, s).exists()]
            if pairs:
                res[g][arm] = compare(pairs) | {"have": len(pairs), "of": len(subs)}
    per = {}
    for s in [s for v in groups.values() for s in v]:
        per[s] = {"C": len(_flips(LC_OUT / name / "L3" / f"{s}.json"))}
        for arm in ("C2", "A", "S", "R"):
            p = _arm_path(name, arm, s)
            if p.exists():
                c, x = _flips(LC_OUT / name / "L3" / f"{s}.json"), _flips(p)
                per[s][arm] = (len(x), _match(c, x, 0.25))
    res["_per_subject"] = per
    return res


HANDCHECK = [  # 12 chunked flips that reversed within 6 months, sampled with seed 20261213 from the original 6 subjects.
    # (subject, flip month, class, note). Classes: thread = one or two threads' tone, or a swing between different
    # products inside the subject, not HN's overall view; real = a shift full context also marks, undone by the next slice.
    ("cloud-hosting-costs", "2021-04", "thread", "Fly.io praised in one launch thread; three months later Hetzner price complaints flip it back"),
    ("css-frameworks", "2018-09", "real", "Tailwind's launch; full context starts its mixed phase in 2018-07. Chunking flips back to positive in 2019-02"),
    ("vcs-migrations", "2014-08", "thread", "one 43-point 'Why Git sucks?' thread; full context: positive 2011-2016"),
    ("privacy-messengers", "2023-04", "thread", "one 10-point thread about an army using Matrix; full context: negative 2022-10 to 2024-01"),
    ("vcs-migrations", "2023-11", "thread", "Git UI complaints in the Firefox-moves-to-Git thread, inside full context's long 'Git is too hard' phase"),
    ("web-servers", "2023-09", "thread", "a 21-point Nginx Unit thread turned into Caddy vs nginx; full context: positive"),
    ("privacy-messengers", "2021-04", "real", "Signal's payments backlash; full context starts a skeptical phase the same month and holds it to 2022-09. Chunking flips back in 2021-07"),
    ("ai-coding-assistants", "2026-04", "unclear", "Cursor 3 and usage-based billing threads; full context changes phase a month later"),
    ("ai-coding-assistants", "2022-01", "thread", "one thread of Copilot experience reports; full context: skeptical 2021-07 to 2022-05"),
    ("cloud-hosting-costs", "2026-02", "thread", "a 24-point Heroku wind-down thread, while full context's phase is about Hetzner becoming the default"),
    ("cloud-hosting-costs", "2013-04", "thread", "a Heroku staff Q&A thread on routing; flips back a month later"),
    ("cloud-hosting-costs", "2022-08", "thread", "Heroku's free-tier removal: the same thread's grief and migration optimism became two flips in one month"),
]


def arm_stats(name: str, subjects: list[str], arm: str) -> dict | None:
    """Flip count, how long flips hold, January-dated share, and two-way agreement with C (±3 months and ±1 year)."""
    have = [s for s in subjects if _arm_path(name, arm, s).exists()]
    if not have:
        return None
    fl = [_flips(_arm_path(name, arm, s)) for s in have]
    hold = [h for f in fl for h in _lasting(f)]
    flat = [r for f in fl for r in f]
    out = {"have": len(have), "of": len(subjects), "flips": len(flat),
           "hold": round(st.median(hold), 2) if hold else None,
           "rev6": round(sum(h < 0.5 for h in hold) / len(hold), 2) if hold else None,
           "jan": round(sum(r["when"][5:7] == "01" for r in flat) / len(flat), 2) if flat else None}
    if arm != "C":
        for w, k in ((0.25, "3mo"), (1.0, "1y")):
            a = self_agreement(name, have, "C", arm, w)
            out[f"agree_{k}"], out[f"chance_{k}"] = a["share"], a["chance_share"]
    return out


ARM_ROWS = [("C", "Full context, one call (the main run)", "0.5–3.2M"),
            ("C2", "Full context, run again", "0.5–3.2M"),
            ("A", "Chunked: time slices + a merge call", "~100K each"),
            ("S", "All 20 years, random sample", "~100K"),
            ("S2", "All 20 years, a second random sample", "~100K"),
            ("R", "All 20 years, search-picked", "~100K")]


def stress_report(name: str) -> dict:
    small, big = L3_SUBJECTS.split(","), BIG_SUBJECTS.split(",")
    groups = {"all": small + big, "small": small, "big": big}
    res = {g: {a: arm_stats(name, subs, a) for a, _, _ in ARM_ROWS} for g, subs in groups.items()}
    res["repeat"] = {g: {"C-C2": {w: self_agreement(name, subs, "C", "C2", w) for w in (0.25, 1.0)},
                         "S-S2": {w: self_agreement(name, subs, "S", "S2", w) for w in (0.25, 1.0)}} for g, subs in groups.items()}
    pct = lambda x: "–" if x is None else f"{round(100 * x)}%"
    L = ["# L3 stress test: what does \"when did HN change its mind?\" actually need?", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by `hns ablation l3-stress-report` (no model call). Run `{name}`.", "",
         "[ablation_l3.md](ablation_l3.md) found that time-chunking can't tell a lasting change of HN's mind from a swing. "
         "That result had three weak spots: only 6 subjects, all under 1.2M tokens; no check of whether a 100K-token model reading a thinned copy "
         "of all 20 years would do as well; and no rerun of the long read itself, so no idea how much of it is noise. This report covers all three.", "",
         "Every arm gets the same L3 instructions (the phases of HN's consensus, and the flips between them), the same model and effort, and the same parser.", "",
         "- **Full context, run again:** the identical prompt a second time. This is the ceiling for agreement: no arm can be expected to agree with the main run more than the main run agrees with itself.",
         "- **Chunked:** ~100K-token time slices with the same instructions, then a merge call over their PHASE and FLIP lines.",
         "- **Random sample:** every quarter's comments thinned at random to fit ~100K tokens in total (1 in 6 for the smallest subject, 1 in 33 for the largest), one call. The context says it's a sample. A second sample with another seed measures how much the sample matters.",
         "- **Search-picked:** the same ~100K budget per quarter, filled with the comments most similar (local `bge-small`, first 300 characters of each comment) to the subject and to opinions about it. One call.", "",
         "Measures: **held** is the median years until the next flip; **reversed** is the share of flips undone within 6 months; **January** is the share of flips dated to a January "
         "(8% if dates were spread evenly: a high share means year-rounded guesses). **Agreement** is two-way: flips in the same direction within 3 months (or a year) of the main run's, "
         "as a share of both runs' flips, so an arm that reports many extra flips is penalized. Chance shifts one run's dates by a random ±4 years (200 draws).", ""]
    A_, C_, C2, S_, R_ = (res["all"][k] for k in ("A", "C", "C2", "S", "R"))
    if all((A_, C_, C2, S_, R_)):
        L += ["## Result", "",
              f"- **Time-chunking is what breaks this task.** Chunked reading reports {A_['flips']} flips on {A_['have']} subjects; {pct(A_['rev6'])} are undone within six months. "
              f"In a hand check, most of its short-lived flips were one or two threads' tone (below).",
              f"- **A 100K read of all 20 years doesn't break it.** A random sample keeps the shape (flips hold a median of {S_['hold']} years, {pct(S_['rev6'])} undone within six months), "
              f"and so does a search-picked one ({R_['hold']} years, {pct(R_['rev6'])}). Each agrees with the main long read about as well as the long read agrees with its own rerun: "
              f"within three months, {pct(S_['agree_3mo'])} (random) and {pct(R_['agree_3mo'])} (search-picked) against {pct(C2['agree_3mo'])} (rerun); within a year, "
              f"{pct(S_['agree_1y'])} and {pct(R_['agree_1y'])} against {pct(C2['agree_1y'])}.",
              f"- **Full context's exact flip dates don't repeat.** Its rerun keeps the shape (median hold {C2['hold']} years) and often the same sequence of shifts, but matches only "
              f"{pct(C2['agree_3mo'])} of flips within three months and {pct(C2['agree_1y'])} within a year. On the bigger subjects both runs often round a flip to a January.",
              *([f"- **One soft spot for the 100K reads:** on the six biggest subjects (1 in 17 to 1 in 33 comments kept), the search-picked read's agreement within three months "
                 f"fell to chance ({pct(Rb['agree_3mo'])}, chance {pct(Rb['chance_3mo'])}), though within a year it held ({pct(Rb['agree_1y'])}). The random samples didn't drop "
                 f"({pct(Sb['agree_3mo'])} and {pct(S2b['agree_3mo'])}; the rerun: {pct(C2b['agree_3mo'])})."]
                if (Rb := res["big"]["R"]) and (Sb := res["big"]["S"]) and (S2b := res["big"]["S2"]) and (C2b := res["big"]["C2"]) else []),
              "- **So L3 needs the whole timeline in one view, not long context.** At up to 3.2M tokens of input, a 100K view of the same 20 years did as well on every measure we have. "
              "One reason: the L3 input is already a sample (the three most-discussed threads of each quarter), and the task asks for a coarse shape.", ""]
    for g, title in (("all", "All 12 subjects"), ("small", "The original 6 subjects (0.5–1.2M tokens; the samples keep 1 in 6 to 1 in 12)"),
                     ("big", "6 bigger subjects (1.7–3.2M tokens; the samples keep 1 in 17 to 1 in 33)")):
        L += [f"## {title}", "",
              "| Arm | Context per call | Subjects | Flips | Held (years) | Reversed within 6 months | Dated January | Agreement ±3 months (chance) | Agreement ±1 year (chance) |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
        for a, label, ctx in ARM_ROWS:
            x = res[g][a]
            if not x:
                L.append(f"| {label} | {ctx} | pending | | | | | | |")
                continue
            have = f"{x['have']}" if x["have"] == x["of"] else f"{x['have']} of {x['of']}"
            ag = lambda k: "–" if a == "C" else f"{pct(x['agree_' + k])} ({pct(x['chance_' + k])})"
            L.append(f"| {label} | {ctx} | {have} | {x['flips']} | {x['hold']} | {pct(x['rev6'])} | {pct(x['jan'])} | {ag('3mo')} | {ag('1y')} |")
        L.append("")
    L += ["## Repeatability", "", "The same kind of read twice, scored against each other the same way.", "",
          "| Pair | Subjects | Agreement ±3 months (chance) | Agreement ±1 year (chance) |", "|---|---:|---:|---:|"]
    for k, label in (("C-C2", "Full context vs full context, run again"), ("S-S2", "Random sample vs another random sample")):
        r3, r1 = res["repeat"]["all"][k][0.25], res["repeat"]["all"][k][1.0]
        if r3:
            L.append(f"| {label} | {r3['subjects']} | {pct(r3['share'])} ({pct(r3['chance_share'])}) | {pct(r1['share'])} ({pct(r1['chance_share'])}) |")
    n = {k: sum(1 for h in HANDCHECK if h[2] == k) for k in ("thread", "real", "unclear")}
    L += ["", "## Hand check: what are chunking's short-lived flips?", "",
          "We sampled 12 chunked flips (original 6 subjects) whose new stance lasted under 6 months (seed 20261213) and read the comments each cites as its trigger, "
          f"next to what full context said for that date. **{n['thread']} of 12** are one or two threads' tone, or a swing between different products inside the subject, "
          f"not a change in HN's overall view. **{n['real']}** are real shifts that full context also marks, which chunking then reversed within months. {n['unclear']} is unclear.", "",
          "| Subject | Flip | Class | What the cited comments show |", "|---|---|---|---|"]
    for s_, m, c, note in HANDCHECK:
        L.append(f"| {s_} | {m} | {c} | {note} |")
    L += ["", "## Tried and dropped", "",
          "- **Slice edges.** Chunked flips sit within a month of a slice edge 27% of the time, but full context's flips sit that close to the same edges 19% of the time without ever seeing them. On 32 flips, that gap is within noise.",
          "- **Month-by-month stance.** Comparing which stance each arm gives every month came out near chance for every arm, including full context against its own rerun. The stance labels shift between runs even when the shape doesn't, so we don't use them.", ""]
    (ROOT / "reports" / "ablation_l3_stress.md").write_text("\n".join(L) + "\n")
    return res


def _stance_months(path: Path) -> dict[int, int]:
    """Month index -> stance score from an output's PHASE lines (a later-starting phase wins an overlap)."""
    rows = json.loads(path.read_text())["rows"]
    out = {}
    for r in sorted((r for r in rows if "phase" in r and r.get("stance") in STANCE), key=lambda r: r["start"] or ""):
        a, b = _ym(r["start"]), _ym(r["end"])
        if a is None or b is None:
            continue
        for m in range(round(a * 12), round(b * 12) + 1):
            out[m] = STANCE[r["stance"]]
    return out


def stance_agreement(name: str, subjects: list[str], arm: str, seed: int = 1, draws: int = 200) -> dict | None:
    """Share of months (where both have a phase) on which the arm's stance is within one step of C's, plus a chance
    baseline from shifting the arm's timeline by a random offset (±4 years)."""
    import random

    pairs = [(_stance_months(LC_OUT / name / "L3" / f"{s}.json"), _stance_months(_arm_path(name, arm, s)))
             for s in subjects if _arm_path(name, arm, s).exists()]
    if not pairs:
        return None

    def agree(shift: int = 0) -> tuple[int, int, int]:
        same = near = n = 0
        for c, x in pairs:
            for m, v in c.items():
                if (m - shift) in x:
                    n += 1
                    d = abs(v - x[m - shift])
                    same += d == 0
                    near += d <= 1
        return same, near, n

    same, near, n = agree()
    rnd = random.Random(seed)
    sh = [agree(rnd.randint(-48, 48)) for _ in range(draws)]
    med = lambda xs: sorted(xs)[len(xs) // 2]
    return {"subjects": len(pairs), "months": n, "same": round(same / n, 2), "within_one": round(near / n, 2),
            "chance_same": round(med([a / max(1, k) for a, _, k in sh]), 2),
            "chance_within_one": round(med([b / max(1, k) for _, b, k in sh]), 2)}


def self_agreement(name: str, subjects: list[str], a1: str, a2: str, w: float = 0.25) -> dict | None:
    """Two runs of the same kind (C vs C2, S vs S2): flips in the same direction within w years, as a share of the mean flip count."""
    pairs = [(_flips(_arm_path(name, a1, s)), _flips(_arm_path(name, a2, s))) for s in subjects
             if _arm_path(name, a1, s).exists() and _arm_path(name, a2, s).exists()]
    if not pairs:
        return None
    import random

    m = sum(_match(x, y, w) for x, y in pairs)
    n1, n2 = sum(len(x) for x, _ in pairs), sum(len(y) for _, y in pairs)
    rnd = random.Random(1)
    base = sorted(sum(_match(x, y, w, rnd.uniform(-4, 4)) for x, y in pairs) for _ in range(200))
    return {"subjects": len(pairs), "flips": (n1, n2), "matched": m, "share": round(2 * m / max(1, n1 + n2), 2),
            "chance_share": round(2 * base[100] / max(1, n1 + n2), 2)}

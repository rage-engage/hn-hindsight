"""L3 ablation: does "when did HN change its mind?" need long context?

The same L3 task (phases of HN's consensus about a subject, and the flips between them) runs:
- A3. Chunked: ~100K-token time slices with the same instructions, then a merge call over the slices' PHASE/FLIP lines.
- C.  Full context: the main run (runs/longctx/<name>/L3).
There's no retrieval arm: "when did opinion flip?" has no query to retrieve with.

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
         "There's no retrieval arm: \"when did opinion flip?\" has no query to retrieve with. "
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
              "A filter can't recover the 20-year shape, because which shifts lasted is only visible across the whole history. That's what the single long call provides.", "",
              "Caveat: C isn't ground truth. Its phases are coarse by design, and a reader could prefer the finer-grained view. What chunking can't produce is the coarse view itself.", ""]
    path.write_text("\n".join(L) + "\n")

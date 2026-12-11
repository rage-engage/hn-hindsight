"""AI Ledger v2: one call per AI-selection window -> minimal per-comment lines (AI_PULSE §4).

Output: runs/ai/<pack>/<wid>.json, plus the raw text in runs/ai/<pack>/raw/<wid>.txt.
- Lines are parsed and validated (the cid exists and is a comment, one record per cid).
- Politics is forced to count-only in the parser.
- Keyword candidates the main call missed get one small follow-up call holding only those
  comments, with their parent and story title.
- Author hashing (k >= 20) happens later in DuckDB, never here.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from hns.ai_select import _items, mentions_ai
from hns.client import SavantError, chat, window_messages
from hns.config import RUNS
from hns.pack import read_window
from hns.passes.p1_discover import _usage, _write_atomic, manifest, window_info
from hns.prompts import ai as prompt
from hns.schemas import ai as schema

OUT = RUNS / "ai"
MAX_TOKENS = 150_000
FOLLOWUP_MIN_MISSED = 5  # follow up when at least this many candidates were missed ...
FOLLOWUP_MIN_SHARE = 0.05  # ... and they are at least this share of the candidates

__all__ = ["OUT", "manifest", "is_done", "run_window"]


def is_done(out: Path, wid: str, sha256: str) -> bool:
    p = out / f"{wid}.json"
    if not p.exists():
        return False
    try:
        d = json.loads(p.read_text())
    except json.JSONDecodeError:
        return False
    return d.get("sha256") == sha256 and d.get("schema_version") == schema.SCHEMA_VERSION


def candidates(window_text: str) -> set[int]:
    """Comments the keyword pre-scan says name an AI product (the coverage check's denominator)."""
    return {i for kind, i, _p, text in _items(window_text) if kind == "C" and mentions_ai(text.split(" | ", 1)[-1])}


def followup_context(window_text: str, missed: set[int], root: dict[int, int]) -> str:
    items = _items(window_text)
    by_id = {it[1]: it for it in items}
    heads = {it[1]: it[3].split("\n", 1)[0] for it in items if it[0] == "S"}
    out, done_heads = [], set()
    for kind, i, parent, text in items:
        if kind != "C" or i not in missed:
            continue
        r = root.get(i)
        if r in heads and r not in done_heads:
            out.append(heads[r])
            done_heads.add(r)
        if parent in by_id and by_id[parent][0] == "C" and parent not in missed:
            out.append(by_id[parent][3])
        out.append(text)
    return "\n".join(out)


async def run_window(http, pack: str, wid: str, *, effort: str = "low", man: dict | None = None,
                     label: str | None = None, out: Path | None = None) -> dict:
    t0 = time.monotonic()
    out = out or OUT / pack
    info = await asyncio.to_thread(window_info, pack, wid, man, False)
    text = await asyncio.to_thread(read_window, pack, wid)
    comment_ids = info.ids - info.story_ids
    meta = {"pass": "ai", "window": f"{pack}:{wid}", "schema_version": schema.SCHEMA_VERSION, "label": label}

    r = await chat(http, window_messages(text, prompt.INSTRUCTIONS, prompt.WINDOW_SYSTEM), max_tokens=MAX_TOKENS,
                   reasoning_effort=effort, cache_key=f"{pack}:{wid}", est_prompt_tokens=info.real_tokens_est, meta=meta)
    calls = [_usage(r)]
    if r.content is None:
        raise SavantError(f"{wid}: no content (finish={r.finish_reason})")
    raw_dir = out / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{wid}.txt.tmp").write_text(r.content)
    os.replace(raw_dir / f"{wid}.txt.tmp", raw_dir / f"{wid}.txt")
    records, rep = schema.parse(r.content, comment_ids)

    cand = candidates(text)
    missed = cand - set(records)
    if len(missed) >= FOLLOWUP_MIN_MISSED and len(missed) >= FOLLOWUP_MIN_SHARE * len(cand):
        ctx = followup_context(text, missed, info.root)
        fm = window_messages(ctx, prompt.FOLLOWUP_INSTRUCTIONS.format(ids=" ".join(map(str, sorted(missed)))), prompt.WINDOW_SYSTEM)
        f = await chat(http, fm, max_tokens=MAX_TOKENS, reasoning_effort=effort, meta=meta | {"label": "followup"})
        calls.append(_usage(f) | {"followup": len(missed)})
        if f.content:
            (raw_dir / f"{wid}.followup.txt").write_text(f.content)
            extra, rep2 = schema.parse(f.content, missed)
            for k, v in rep2.items():
                rep[f"followup_{k}"] = v
            records.update({c: x for c, x in extra.items() if c not in records})
        rep["followup_recovered"] = len(missed - (cand - set(records)))

    got = set(records)
    rep |= {
        "records": len(records),
        "candidates": len(cand),
        "candidates_covered": len(cand & got),
        "coverage": round(len(cand & got) / max(len(cand), 1), 4),
        "records_outside_candidates": len(got - cand),
    }
    rec = {
        "window_id": wid, "pack": pack, "sha256": info.sha256, "schema_version": schema.SCHEMA_VERSION,
        "prompt_version": prompt.PROMPT_VERSION, "effort": effort,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "calls": calls, "validation": rep, "missed_candidates": sorted(cand - got),
        "records": [records[c] for c in sorted(records)],
    }
    _write_atomic(out / f"{wid}.json", rec)
    return {
        "wid": wid, "s": round(time.monotonic() - t0),
        "in": sum(c["prompt_tokens"] for c in calls), "out": sum(c["completion_tokens"] for c in calls),
        "reason": sum(c["reasoning_tokens"] for c in calls),
        "summary": (f"records {len(records)} cov {rep['coverage']:.2f} ({len(cand & got)}/{len(cand)}) "
                    f"extra {rep['records_outside_candidates']} followup {rep.get('followup_recovered', '-')} "
                    f"bad {rep.get('bad_cid', 0)} unk_tok {rep.get('unknown_tokens', 0)}"),
    }

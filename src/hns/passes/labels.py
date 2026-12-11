"""Story labels for the topic mix (SPEC §6), from title lines (Gio, 2026-12-11).

Scope: every live story with >= 10 comments, plus a deterministic 2% sample of the rest
(for submission shares). Stories are packed chronologically into batches of 2,000
`id | domain | title` lines, stored like a window pack under data/windows/<name>, so
the shared runner, manifest and resume logic apply.

Output: runs/labels/<name>/<batch>.json with {id: bucket}. Cost: ~29 output tokens per story.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

from hns.clean import clean_title, domain
from hns.client import SavantError, chat
from hns.config import RUNS
from hns.pack import WINDOWS, _con, _src, enc, read_window, source_files
from hns.passes.p1_discover import _usage, _write_atomic, manifest, window_info
from hns.prompts.p1 import _BUCKET_LINES, WINDOW_SYSTEM
from hns.schemas.p1 import BUCKETS

OUT = RUNS / "labels"
SCHEMA_VERSION = "labels.v1"
BATCH = 2_000
MIN_COMMENTS = 10
SAMPLE_MOD = 50  # 1 in 50 of the other stories

INSTRUCTIONS = (
    "Label every story above with one topic bucket, judging from its title and domain.\nBuckets:\n" + _BUCKET_LINES +
    "\nC1 includes tech policy, regulation, antitrust, elections, politicians and government agencies."
    "\nOutput plain text only, one line per story, in input order: <id> <bucket code>\nNo other text."
)
RETRY_INSTRUCTIONS = (
    "Label ONLY these stories from the list above: {ids}\nBuckets:\n" + _BUCKET_LINES +
    "\nC1 includes tech policy, regulation, antitrust, elections, politicians and government agencies."
    "\nOutput plain text only, one line per story: <id> <bucket code>\nNo other text."
)
_LINE = re.compile(r"^\s*(\d+)\s*[|:,\-]?\s*([ABC]\d{1,2})\b", re.M)

__all__ = ["OUT", "manifest", "is_done", "run_window", "build"]


def build(name: str = "labels-all", first: str | None = None, last: str | None = None) -> Path:
    out = WINDOWS / name
    (out / "ids").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    con = _con()
    rows = con.execute(
        f"""SELECT id, time, descendants, url, title FROM {_src(source_files(first, last))}
            WHERE type = 1 AND deleted = 0 AND dead = 0 AND title <> ''
              AND (descendants >= {MIN_COMMENTS} OR ((CAST(id AS BIGINT) * 2654435761) % 4294967296) % {SAMPLE_MOD} = 0)
            ORDER BY time, id"""
    ).fetchall()
    man = []
    e = enc()
    for b in range(0, len(rows), BATCH):
        chunk = rows[b:b + BATCH]
        wid = f"b{b // BATCH + 1:04d}"
        text = "Hacker News stories, one per line: id | domain | title\n" + "\n".join(
            f"{i} | {domain(u) or 'self'} | {clean_title(ti)}" for i, t, d, u, ti in chunk) + "\n"
        data = text.encode()
        (out / f"{wid}.txt.zst").write_bytes(zstandard.ZstdCompressor(level=10).compress(data))
        pq.write_table(pa.Table.from_pylist([{"id": i, "type": 1, "time": t, "root": i} for i, t, d, u, ti in chunk]),
                       out / "ids" / f"{wid}.parquet")
        man.append({"window_id": wid, "story_time_min": chunk[0][1], "story_time_max": chunk[-1][1],
                    "n_stories": len(chunk), "n_comments": 0, "est_tokens": len(e.encode_ordinary(text)),
                    "real_tokens": None, "sha256": hashlib.sha256(data).hexdigest(),
                    "n_sampled": sum(1 for r in chunk if r[2] < MIN_COMMENTS)})
    pq.write_table(pa.Table.from_pylist(man), out / "manifest.parquet")
    meta = {"name": name, "kind": "story_labels", "min_comments": MIN_COMMENTS, "sample_mod": SAMPLE_MOD,
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "batches": len(man),
            "stories": len(rows), "sampled": sum(m["n_sampled"] for m in man),
            "est_tokens": sum(m["est_tokens"] for m in man)}
    (out / "pack.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=1), f"\n{time.time() - t0:.0f}s")
    return out


def is_done(out: Path, wid: str, sha256: str) -> bool:
    p = out / f"{wid}.json"
    if not p.exists():
        return False
    try:
        d = json.loads(p.read_text())
    except json.JSONDecodeError:
        return False
    return d.get("sha256") == sha256 and d.get("schema_version") == SCHEMA_VERSION


def parse(text: str | None, ids: set[int]) -> dict[int, str]:
    out: dict[int, str] = {}
    for i, b in _LINE.findall(text or ""):
        i = int(i)
        if i in ids and b in BUCKETS and i not in out:
            out[i] = b
    return out


async def run_window(http, pack: str, wid: str, *, effort: str = "low", man: dict | None = None,
                     label: str | None = None, out: Path | None = None) -> dict:
    t0 = time.monotonic()
    out = out or OUT / pack
    info = await asyncio.to_thread(window_info, pack, wid, man, False)
    text = await asyncio.to_thread(read_window, pack, wid)
    meta = {"pass": "labels", "window": f"{pack}:{wid}", "schema_version": SCHEMA_VERSION, "label": label}
    msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text},
            {"role": "user", "content": INSTRUCTIONS}]
    r = await chat(http, msgs, max_tokens=150_000, reasoning_effort=effort, cache_key=f"{pack}:{wid}",
                   est_prompt_tokens=info.real_tokens_est, meta=meta)
    calls = [_usage(r)]
    got = parse(r.content, info.story_ids)
    missing = info.story_ids - set(got)
    if len(missing) > 0.02 * len(info.story_ids):
        rm = msgs[:2] + [{"role": "user", "content": RETRY_INSTRUCTIONS.format(ids=" ".join(map(str, sorted(missing))))}]
        r2 = await chat(http, rm, max_tokens=150_000, reasoning_effort=effort, cache_key=f"{pack}:{wid}",
                        est_prompt_tokens=info.real_tokens_est, meta=meta | {"label": "retry_missing"})
        calls.append(_usage(r2) | {"retry": len(missing)})
        got.update({k: v for k, v in parse(r2.content, missing).items() if k not in got})
        missing = info.story_ids - set(got)
    if not got:
        raise SavantError(f"{wid}: no labels parsed")
    raw_dir = out / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{wid}.txt.tmp").write_text(r.content or "")
    os.replace(raw_dir / f"{wid}.txt.tmp", raw_dir / f"{wid}.txt")
    coverage = round(len(got) / max(len(info.story_ids), 1), 4)
    _write_atomic(out / f"{wid}.json", {
        "window_id": wid, "pack": pack, "sha256": info.sha256, "schema_version": SCHEMA_VERSION, "effort": effort,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "calls": calls,
        "coverage": coverage, "missing": sorted(missing), "labels": {str(k): v for k, v in sorted(got.items())},
    })
    return {"wid": wid, "s": round(time.monotonic() - t0), "in": sum(c["prompt_tokens"] for c in calls),
            "out": sum(c["completion_tokens"] for c in calls), "reason": sum(c["reasoning_tokens"] for c in calls),
            "summary": f"labels {len(got)}/{len(info.story_ids)} cov {coverage:.3f}"}

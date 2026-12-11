"""Backfill from the official HN Firebase API (v0), by item-id range.

The HF dataset stops at id 49,395,220 (2026-08-22). This fetches every id after that, up to
`maxitem` at the time of the first run, one GET per item. It is resumable: ids are fetched in
chunks of CHUNK ids, and each finished chunk is written atomically to data/raw/hnapi/chunks/.
`consolidate()` then writes monthly files to data/raw/hnapi/months/YYYY/YYYY-MM.parquet,
in the HF schema minus `words`. HF null conventions apply: missing values are 0, "" or [].

Usernames (`by`) are stored in data/ only (git-ignored) and are never printed.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from datetime import datetime, timezone

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from hns.config import RAW

API = "https://hacker-news.firebaseio.com/v0"
OUT = RAW / "hnapi"
CHUNKS = OUT / "chunks"
MONTHS = OUT / "months"
STATE = OUT / "state.json"
CHUNK = 20_000
HF_MAX_ID = 49_395_220  # last id in data/raw/data/2026/2026-08.parquet

TYPES = {"story": 1, "comment": 2, "poll": 3, "pollopt": 4, "job": 5}

SCHEMA = pa.schema(
    [
        ("id", pa.uint32()),
        ("deleted", pa.uint8()),
        ("type", pa.int8()),
        ("by", pa.string()),
        ("time", pa.timestamp("us", tz="UTC")),
        ("text", pa.string()),
        ("dead", pa.uint8()),
        ("parent", pa.uint32()),
        ("poll", pa.uint32()),
        ("kids", pa.list_(pa.uint32())),
        ("url", pa.string()),
        ("score", pa.int32()),
        ("title", pa.string()),
        ("parts", pa.list_(pa.uint32())),
        ("descendants", pa.int32()),
    ]
)


def _row(it: dict) -> dict:
    return {
        "id": it["id"],
        "deleted": int(bool(it.get("deleted"))),
        "type": TYPES.get(it.get("type"), 0),
        "by": it.get("by") or "",
        "time": datetime.fromtimestamp(it.get("time") or 0, tz=timezone.utc),
        "text": it.get("text") or "",
        "dead": int(bool(it.get("dead"))),
        "parent": it.get("parent") or 0,
        "poll": it.get("poll") or 0,
        "kids": it.get("kids") or [],
        "url": it.get("url") or "",
        "score": it.get("score") or 0,
        "title": it.get("title") or "",
        "parts": it.get("parts") or [],
        "descendants": it.get("descendants") or 0,
    }


async def _get(http: httpx.AsyncClient, sem: asyncio.Semaphore, id_: int) -> dict | None:
    for attempt in range(10):
        try:
            async with sem:
                r = await http.get(f"/item/{id_}.json")
            if r.status_code == 200:
                return r.json()  # None for ids that don't exist
            if r.status_code not in (408, 429, 500, 502, 503, 504):
                raise RuntimeError(f"item {id_}: HTTP {r.status_code}")
        except (httpx.TransportError, json.JSONDecodeError):
            pass
        await asyncio.sleep(min(60.0, 2.0**attempt) * (0.5 + random.random()))
    raise RuntimeError(f"item {id_}: gave up after 10 attempts")


def _state(end: int | None) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    if STATE.exists():
        st = json.loads(STATE.read_text())
        if end and end != st["end"]:
            st["end"] = end
            STATE.write_text(json.dumps(st))
        return st
    if end is None:
        end = int(httpx.get(f"{API}/maxitem.json", timeout=30).json())
    st = {"start": HF_MAX_ID + 1, "end": end, "fetched_at": datetime.now(timezone.utc).isoformat()}
    STATE.write_text(json.dumps(st))
    return st


async def _run(end: int | None, concurrency: int) -> None:
    st = _state(end)
    start, end = st["start"], st["end"]
    CHUNKS.mkdir(parents=True, exist_ok=True)
    chunk_starts = list(range(start, end + 1, CHUNK))
    todo = [c for c in chunk_starts if not (CHUNKS / f"c{c:010d}.parquet").exists()]
    print(f"ids {start:,}..{end:,}: {len(chunk_starts)} chunks, {len(todo)} to do, concurrency {concurrency}", flush=True)

    sem = asyncio.Semaphore(concurrency)
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    t0, done_ids = time.time(), 0
    async with httpx.AsyncClient(base_url=API, timeout=httpx.Timeout(30, connect=15), limits=limits) as http:
        for c in todo:
            hi = min(c + CHUNK - 1, end)
            items = await asyncio.gather(*(_get(http, sem, i) for i in range(c, hi + 1)))
            rows = [_row(it) for it in items if it]
            table = pa.Table.from_pylist(rows, schema=SCHEMA)
            path = CHUNKS / f"c{c:010d}.parquet"
            tmp = path.with_suffix(".tmp")
            pq.write_table(table, tmp, compression="zstd")
            tmp.rename(path)
            done_ids += hi - c + 1
            rate = done_ids / (time.time() - t0)
            left = sum(min(x + CHUNK - 1, end) - x + 1 for x in todo) - done_ids
            last_t = max((r["time"] for r in rows), default=None)
            print(
                f"chunk {c:,}: {len(rows):,} items, {hi - c + 1 - len(rows)} null | "
                f"{rate:,.0f} ids/s | ETA {left / rate / 60:,.0f} min | up to {last_t:%Y-%m-%d %H:%M}",
                flush=True,
            )


def backfill(end: int | None = None, concurrency: int = 64) -> None:
    asyncio.run(_run(end, concurrency))
    consolidate()


def consolidate() -> None:
    """Merge chunks into monthly files by item time (UTC), deduplicated by id."""
    import duckdb

    st = json.loads(STATE.read_text())
    expected = len(range(st["start"], st["end"] + 1, CHUNK))
    have = len(list(CHUNKS.glob("c*.parquet")))
    if have < expected:
        print(f"consolidate: only {have}/{expected} chunks present, skipping", flush=True)
        return
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    src = f"read_parquet('{CHUNKS}/c*.parquet')"
    months = [m for (m,) in con.execute(f"SELECT DISTINCT strftime(time, '%Y-%m') FROM {src} ORDER BY 1").fetchall()]
    for m in months:
        out = MONTHS / m[:4] / f"{m}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp.parquet")
        con.execute(f"""COPY (SELECT * FROM {src} WHERE strftime(time, '%Y-%m') = '{m}'
                              QUALIFY row_number() OVER (PARTITION BY id) = 1 ORDER BY id)
                        TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)""")
        tmp.rename(out)
        n, lo, hi = con.execute(f"SELECT count(*), min(time), max(time) FROM read_parquet('{out}')").fetchone()
        print(f"{m}: {n:,} items, {lo} .. {hi}", flush=True)

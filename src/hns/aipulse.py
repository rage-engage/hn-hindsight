"""AI Pulse aggregates (AI_PULSE §5-6) from AI Ledger v2 records.

- Records come from runs/ai/<pack>/w*.json (tagged pilot dirs `<pack>@<tag>` are skipped).
- Each record is joined to its comment's time and author in DuckDB AFTER extraction.
  Authors are hashed with HMAC-SHA256(HNS_SALT, by). The hash table stays in data/aipulse/
  (git-ignored) and raw handles never leave this function.
- Published tables are aggregates only. Any cell counting people with k < 20 is suppressed.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path

import pyarrow as pa

from hns.config import DATA, RUNS, load_env
from hns.pack import _con, _src, source_files

OUT = DATA / "aipulse"
K_MIN = 20


def _salt() -> bytes:
    load_env()
    s = os.environ.get("HNS_SALT")
    if not s:
        raise RuntimeError("HNS_SALT is not set (expected in .env)")
    return s.encode()


def author_hash(by: str, salt: bytes) -> str:
    return hmac.new(salt, by.encode(), hashlib.sha256).hexdigest()


def load_records() -> pa.Table:
    rows = {"cid": [], "p": [], "mod": [], "rel": [], "sent": [], "lock": [], "asp": [], "sw": [], "pack": []}
    for d in sorted((RUNS / "ai").glob("*")):
        if not d.is_dir() or "@" in d.name:
            continue
        for f in sorted(d.glob("w*.json")):
            rec = json.loads(f.read_text())
            for r in rec["records"]:
                for m in r["m"]:
                    rows["cid"].append(r["cid"])
                    rows["p"].append(m["p"])
                    rows["mod"].append(m["mod"])
                    rows["rel"].append(m["rel"])
                    rows["sent"].append(m["sent"])
                    rows["lock"].append(r["lock"])
                    rows["asp"].append(json.dumps(r["asp"]))
                    rows["sw"].append(json.dumps(r["sw"]))
                    rows["pack"].append(d.name)
    return pa.table(rows)


def build() -> Path:
    """Join records to time + hashed author; write data/aipulse/mentions.parquet and weekly aggregates."""
    OUT.mkdir(parents=True, exist_ok=True)
    recs = load_records()
    con = _con()
    con.register("recs", recs)
    cids = pa.table({"id": sorted(set(recs.column("cid").to_pylist()))})
    con.register("cids", cids)
    meta = con.execute(
        f"""SELECT s.id, s.time, s."by" FROM {_src(source_files('2022-11'))} s JOIN cids USING (id)"""
    ).fetchall()
    salt = _salt()
    hashes = {i: author_hash(by, salt) if by else None for i, _t, by in meta}
    times = {i: t for i, t, _by in meta}
    del meta  # raw handles go out of scope here
    con.register("cm", pa.table({"cid": list(times), "time": list(times.values()), "author": [hashes[i] for i in times]}))
    con.execute(f"""COPY (SELECT r.*, cm.time, cm.author, date_trunc('week', cm.time) AS week
                          FROM recs r JOIN cm USING (cid)) TO '{OUT / "mentions.parquet"}' (FORMAT parquet)""")
    m = f"read_parquet('{OUT / 'mentions.parquet'}')"
    # Weekly per provider: comments, distinct self-reported current users (WASU), sentiment, praise share.
    con.execute(f"""COPY (
        SELECT week, p AS provider,
               count(*) AS mentions,
               count(DISTINCT author) AS authors,
               count(DISTINCT author) FILTER (WHERE rel = 'current') AS wasu,
               avg(sent) FILTER (WHERE NOT asp LIKE '%politics%') AS sentiment,
               avg(CASE WHEN sent > 0 THEN 1 ELSE 0 END) FILTER (WHERE NOT asp LIKE '%politics%') AS praise_share
        FROM {m} GROUP BY 1, 2
    ) TO '{OUT / "weekly_raw.parquet"}' (FORMAT parquet)""")
    # Published version: suppress people-counting cells with k < K_MIN.
    con.execute(f"""COPY (
        SELECT week, provider, mentions,
               CASE WHEN authors >= {K_MIN} THEN authors END AS authors,
               CASE WHEN wasu >= {K_MIN} THEN wasu END AS wasu,
               CASE WHEN authors >= {K_MIN} THEN sentiment END AS sentiment,
               CASE WHEN authors >= {K_MIN} THEN praise_share END AS praise_share
        FROM read_parquet('{OUT / "weekly_raw.parquet"}')
    ) TO '{OUT / "weekly_public.parquet"}' (FORMAT parquet)""")
    n = con.execute(f"SELECT count(*), count(DISTINCT cid), count(DISTINCT author) FROM {m}").fetchone()
    print(f"aipulse: {n[0]:,} provider mentions in {n[1]:,} comments by {n[2]:,} hashed authors -> {OUT}")
    return OUT


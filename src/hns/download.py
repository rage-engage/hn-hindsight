"""Fetch the raw monthly Parquet files from Hugging Face (resumable)."""

from __future__ import annotations

import os
import time

from hns.config import HF_REPO, RAW


def download(max_workers: int = 16) -> str:
    # hf_xet handles Xet-backed repos; high-performance mode uses more bandwidth and CPU.
    os.environ.setdefault("HF_XET_HIGH_PERFORMANCE", "1")
    from huggingface_hub import snapshot_download

    RAW.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    path = snapshot_download(
        repo_id=HF_REPO,
        repo_type="dataset",
        # Monthly files + per-month counts + the dataset card. Skip today/ (live 5-minute blocks).
        allow_patterns=["data/*", "stats.csv", "README.md"],
        local_dir=str(RAW),
        max_workers=max_workers,
    )
    print(f"download complete in {time.time() - t0:.0f}s -> {path}", flush=True)
    return path


# The HF dataset's live pipeline stopped on 2026-08-23. Its upstream, the public ClickHouse
# playground, is current, so the missing months are pulled from there into data/raw/backfill/
# (same schema minus `words`). The HF files are never modified.
CLICKHOUSE_URL = "https://sql-clickhouse.clickhouse.com/?user=demo"
BACKFILL = RAW / "backfill"


def _month_bounds(month: str) -> tuple[str, str]:
    y, m = map(int, month.split("-"))
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    return f"{y:04d}-{m:02d}-01 00:00:00", f"{ny:04d}-{nm:02d}-01 00:00:00"


PAGE_ROWS = 10_000  # the playground's demo user caps results at 10K rows per query


def backfill(months: list[str]) -> None:
    """Resumable: pages are kept in a per-month folder until the month is merged."""
    import shutil

    import duckdb
    import httpx
    import pyarrow.parquet as pq

    with httpx.Client(timeout=httpx.Timeout(600, connect=30)) as http:
        for month in months:
            lo, hi = _month_bounds(month)
            out = BACKFILL / month[:4] / f"{month}.parquet"
            if out.exists():
                print(f"{month}: exists, skipping", flush=True)
                continue
            pages = BACKFILL / month[:4] / f".{month}.pages"
            pages.mkdir(parents=True, exist_ok=True)
            done = sorted(pages.glob("p*.parquet"))
            last_id = max((pq.read_table(p, columns=["id"])["id"].to_pylist()[-1] for p in done), default=0)
            t0, n_pages = time.time(), len(done)
            while True:
                q = f"""SELECT id, deleted, CAST(type, 'Int8') AS type, by, toTimeZone(time, 'UTC') AS time, text,
                               dead, parent, poll, kids, url, score, title, parts, descendants
                        FROM hackernews.hackernews
                        WHERE time >= toDateTime('{lo}', 'UTC') AND time < toDateTime('{hi}', 'UTC') AND id > {last_id}
                        ORDER BY id LIMIT {PAGE_ROWS} FORMAT Parquet"""
                for attempt in range(6):
                    r = http.post(CLICKHOUSE_URL, content=q)
                    if r.status_code == 200:
                        break
                    print(f"{month}: HTTP {r.status_code} (attempt {attempt + 1}): {r.text[:200]}", flush=True)
                    time.sleep(5 * 2**attempt)
                else:
                    raise RuntimeError(f"{month}: giving up after repeated errors")
                page = pages / f"p{n_pages:05d}.parquet"
                tmp = page.with_suffix(".tmp")
                tmp.write_bytes(r.content)
                ids = pq.read_table(tmp, columns=["id"])["id"].to_pylist()
                if not ids:
                    tmp.unlink()
                    break
                tmp.rename(page)
                n_pages += 1
                last_id = ids[-1]
                if len(ids) < PAGE_ROWS:
                    break
                time.sleep(0.2)  # be gentle with a free public endpoint

            # Normalize to the HF schema (time as UTC timestamp) and drop duplicate ids.
            con = duckdb.connect()
            con.execute("SET TimeZone='UTC'")
            src = f"read_parquet('{pages}/p*.parquet')"
            tmp_out = out.with_suffix(".tmp.parquet")
            con.execute(f"""
                COPY (
                  SELECT id::UINTEGER id, deleted::UTINYINT deleted, type::TINYINT type, "by",
                         time::TIMESTAMPTZ time, text, dead::UTINYINT dead, parent::UINTEGER parent,
                         poll::UINTEGER poll, kids, url, score::INTEGER score, title, parts,
                         descendants::INTEGER descendants
                  FROM {src}
                  QUALIFY row_number() OVER (PARTITION BY id ORDER BY time DESC) = 1
                  ORDER BY id
                ) TO '{tmp_out}' (FORMAT parquet, COMPRESSION zstd)""")
            n_raw = con.execute(f"SELECT count(*) FROM {src}").fetchone()[0]
            n, lo_t, hi_t = con.execute(f"SELECT count(*), min(time), max(time) FROM read_parquet('{tmp_out}')").fetchone()
            tmp_out.rename(out)
            shutil.rmtree(pages)
            print(f"{month}: {n:,} rows in {n_pages} pages ({n_raw - n} dup ids dropped), "
                  f"{lo_t} .. {hi_t}, {time.time() - t0:.0f}s", flush=True)

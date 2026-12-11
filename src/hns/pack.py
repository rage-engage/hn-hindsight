"""P0 Pack (SPEC §5.1, adjusted by reports/api_probe.md).

Stages (each one resumable / re-runnable on its own):
  1. roots()   — the root story id of every item in the archive, by pointer jumping in DuckDB.
                 -> data/derived/roots.parquet (id, root)
  2. threads() — per story-month: every live story with its live comments in tree order, cleaned
                 and token-counted. -> data/derived/blocks/YYYY-MM.parquet (one row per thread)
                 and data/derived/blockids/YYYY-MM.parquet (id, type, time, root of every live item).
  3. windows() — greedy grouping of whole threads, in story-time order, into windows of ~target
                 estimated tokens. Mega-threads are split by top-level subtree with the story
                 header repeated. -> data/windows/<name>/wNNNN.txt.zst, ids/wNNNN.parquet,
                 manifest.parquet

Format (token-lean, every item addressable by id, **no usernames**):
    #S 15886238 | 2017-12-07 | pts 812 | cmts 643 | bitcoin.org | Bitcoin hits $15,000
    #C 15886301 ^15886238 | <clean text>
Only header lines start with `#` (clean.py escapes `#` at the start of text lines).

Scope rules: a thread belongs to its story's month. Comments on stories older than the first
packed month are not packed (they're rare; counted in the pack stats). Dead or deleted stories
drop their whole thread. Dead or deleted comments are not printed, but their live replies are,
in place, with `^parent` pointing at the removed comment.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

from hns.clean import clean_html, clean_title, domain, story_format
from hns.config import DATA, RAW

DERIVED = DATA / "derived"
ROOTS = DERIVED / "roots.parquet"
BLOCKS = DERIVED / "blocks"
BLOCKIDS = DERIVED / "blockids"
WINDOWS = DATA / "windows"

COMMENT_CAP = 1500  # tokens per comment or story text (SPEC §5.1)
TOKENS_PER_REAL = 0.977  # our o200k estimate / Savant prompt_tokens (reports/api_probe.md)

_ENC = None


def enc():
    global _ENC
    if _ENC is None:
        import tiktoken

        _ENC = tiktoken.get_encoding("o200k_base")
    return _ENC


def ntok(s: str) -> int:
    return len(enc().encode_ordinary(s))


# ---------------------------------------------------------------- sources


def source_files(first_month: str | None = None, last_month: str | None = None) -> list[str]:
    """HF monthly files plus HN API backfill months, optionally limited to [first_month, last_month]."""
    files = sorted(str(p) for p in (RAW / "data").glob("*/*.parquet"))
    files += sorted(str(p) for p in (RAW / "hnapi" / "months").glob("*/*.parquet"))
    if first_month:
        files = [f for f in files if Path(f).stem >= first_month]
    if last_month:
        files = [f for f in files if Path(f).stem <= last_month]
    return files


def _add_months(month: str, k: int) -> str:
    y, m = map(int, month.split("-"))
    y, m = divmod(y * 12 + m - 1 + k, 12)
    return f"{y:04d}-{m + 1:02d}"


LATE_COMMENT_MONTHS = 2  # comments are gathered from the story month and this many months after


def _src(files: list[str]) -> str:
    lst = ", ".join(f"'{f}'" for f in files)
    return f"read_parquet([{lst}], union_by_name=true)"


def _con() -> duckdb.DuckDBPyConnection:
    DERIVED.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    con.execute(f"SET temp_directory='{DERIVED / 'duckdb_tmp'}'")
    con.execute("SET preserve_insertion_order=false")
    con.execute("SET enable_progress_bar=false")
    return con


# ---------------------------------------------------------------- 1. roots


def roots() -> None:
    t0 = time.time()
    con = _con()
    con.execute(
        f"""CREATE TABLE r AS SELECT id, CASE WHEN type IN (2, 4) AND parent <> 0 THEN parent ELSE id END AS up
            FROM {_src(source_files())}"""
    )
    for i in range(64):
        pending = con.execute("SELECT count(*) FROM r a JOIN r b ON a.up = b.id WHERE b.up <> b.id").fetchone()[0]
        print(f"roots: iteration {i}, {pending:,} items not yet at their root", flush=True)
        if pending == 0:
            break
        con.execute("CREATE OR REPLACE TABLE r AS SELECT a.id, coalesce(b.up, a.up) AS up FROM r a LEFT JOIN r b ON a.up = b.id")
    tmp = ROOTS.with_suffix(".tmp.parquet")
    con.execute(f"COPY (SELECT id, up AS root FROM r ORDER BY id) TO '{tmp}' (FORMAT parquet, COMPRESSION zstd)")
    tmp.rename(ROOTS)
    n = con.execute(f"SELECT count(*) FROM read_parquet('{ROOTS}')").fetchone()[0]
    print(f"roots: {n:,} items -> {ROOTS} in {time.time() - t0:.0f}s", flush=True)


# ---------------------------------------------------------------- 2. threads


def _cap(text: str) -> tuple[str, bool]:
    toks = enc().encode_ordinary(text)
    if len(toks) <= COMMENT_CAP:
        return text, False
    return enc().decode(toks[:COMMENT_CAP]) + f" [… {len(toks) - COMMENT_CAP} tokens elided]", True


def story_header(s: dict) -> str:
    date = s["time"].strftime("%Y-%m-%d")
    d = domain(s.get("url")) or "self"
    return f"#S {s['id']} | {date} | pts {s.get('score') or 0} | cmts {s.get('descendants') or 0} | {d} | {clean_title(s.get('title'))}"


def render_thread(story: dict, comments: list[dict]) -> dict:
    """Render one thread. `comments` holds every comment under the story, live or not.

    Returns text, est_tokens, head_chars/head_tokens (story header + story text), the char offset
    and token count of each top-level subtree, the live comment ids in order, and stats.
    """
    head_lines = [story_header(story)]
    truncated = 0
    if story.get("text"):
        body, cut = _cap(clean_html(story["text"]))
        truncated += cut
        if body:
            head_lines.append(body)
    head = "\n".join(head_lines)
    head_tokens = ntok(head) + 1

    by_id = {c["id"]: c for c in comments}
    children: dict[int, list[int]] = {}
    for c in comments:
        children.setdefault(c["parent"], []).append(c["id"])

    def ordered(pid: int, kids: list[int] | None) -> list[int]:
        ch = children.get(pid, [])
        if not ch:
            return []
        pos = {k: i for i, k in enumerate(kids or [])}
        return sorted(ch, key=lambda k: (pos.get(k, len(pos)), k))

    parts: list[str] = [head]
    sub_offsets: list[int] = []
    sub_tokens: list[int] = []
    ids: list[int] = []
    offset = len(head) + 1
    for top in ordered(story["id"], story.get("kids")):
        lines: list[str] = []
        stack = [top]
        while stack:
            cid = stack.pop()
            c = by_id[cid]
            if not c["deleted"] and not c["dead"]:
                body, cut = _cap(clean_html(c.get("text")))
                truncated += cut
                if body:
                    lines.append(f"#C {cid} ^{c['parent']} | {body}")
                    ids.append(cid)
            stack.extend(reversed(ordered(cid, c.get("kids"))))
        if lines:
            sub = "\n".join(lines)
            sub_offsets.append(offset)
            sub_tokens.append(ntok(sub) + 1)
            parts.append(sub)
            offset += len(sub) + 1
    text = "\n".join(parts)
    return {
        "text": text,
        "est_tokens": head_tokens + sum(sub_tokens),
        "head_chars": len(head),
        "head_tokens": head_tokens,
        "sub_offsets": sub_offsets,
        "sub_tokens": sub_tokens,
        "comment_ids": ids,
        "truncated": truncated,
    }


_THREAD_COLS = ["root", "id", "type", "deleted", "dead", "parent", "kids", "time", "score", "descendants", "url", "title", "text"]


def _build_month(args: tuple[str, Path, Path, Path]) -> dict:
    month, derived, blocks_dir, blockids_dir = args
    src = derived / "threads_raw" / f"m={month}"
    if not src.exists():  # a month with no live stories (e.g. 2006-11, before HN's launch)
        return {"month": month, "stories": 0, "comments": 0, "est_tokens": 0, "truncated": 0}
    tbl = pq.read_table(src, columns=_THREAD_COLS)
    cols = {c: tbl.column(c).to_pylist() for c in _THREAD_COLS}
    n = tbl.num_rows
    del tbl
    stories: dict[int, dict] = {}
    comments: dict[int, list[dict]] = {}
    for i in range(n):
        row = {c: cols[c][i] for c in _THREAD_COLS}
        if row["id"] == row["root"]:
            stories[row["id"]] = row
        elif row["type"] == 2:
            comments.setdefault(row["root"], []).append(row)
    del cols

    blocks, idrows = [], []
    truncated = 0
    for sid in sorted(stories, key=lambda k: (stories[k]["time"], k)):
        s = stories[sid]
        r = render_thread(s, comments.get(sid, []))
        truncated += r["truncated"]
        blocks.append(
            {
                "root": sid,
                "story_time": s["time"],
                "fmt": story_format(clean_title(s.get("title"))),
                "n_comments": len(r["comment_ids"]),
                "est_tokens": r["est_tokens"],
                "head_chars": r["head_chars"],
                "head_tokens": r["head_tokens"],
                "sub_offsets": r["sub_offsets"],
                "sub_tokens": r["sub_tokens"],
                "text": r["text"],
            }
        )
        idrows.append({"id": sid, "type": 1, "time": s["time"], "root": sid})
        ctime = {c["id"]: c["time"] for c in comments.get(sid, [])}
        idrows.extend({"id": cid, "type": 2, "time": ctime[cid], "root": sid} for cid in r["comment_ids"])

    for d in (blocks_dir, blockids_dir):
        d.mkdir(parents=True, exist_ok=True)
    for rows, d in ((blocks, blocks_dir), (idrows, blockids_dir)):
        out = d / f"{month}.parquet"
        tmp = out.with_suffix(".tmp")
        pq.write_table(pa.Table.from_pylist(rows), tmp, compression="zstd")
        tmp.rename(out)
    return {
        "month": month,
        "stories": len(blocks),
        "comments": sum(b["n_comments"] for b in blocks),
        "est_tokens": sum(b["est_tokens"] for b in blocks),
        "truncated": truncated,
    }


def _months(first: str, last: str) -> list[str]:
    y, m = map(int, first.split("-"))
    out = []
    while f"{y:04d}-{m:02d}" <= last:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def threads(first: str, last: str, workers: int = 8, force: bool = False) -> list[dict]:
    months = _months(first, last)
    todo = [m for m in months if force or not (BLOCKS / f"{m}.parquet").exists()]
    if not todo:
        print("threads: all months already built", flush=True)
        return []
    if not ROOTS.exists():
        raise RuntimeError("run `hns pack roots` first")
    t0 = time.time()
    con = _con()
    lo = f"{todo[0]}-01"
    y, m = map(int, todo[-1].split("-"))
    hi = f"{y + (m == 12):04d}-{(m % 12) + 1:02d}-01"
    raw_dir = DERIVED / "threads_raw"
    import shutil

    for m in todo:  # never mix files from an earlier gather into a rebuilt month
        shutil.rmtree(raw_dir / f"m={m}", ignore_errors=True)
    con.execute(
        f"""CREATE TABLE s AS SELECT id AS root, strftime(time, '%Y-%m') AS m
            FROM {_src(source_files(todo[0], todo[-1]))}
            WHERE type = 1 AND deleted = 0 AND dead = 0 AND time >= TIMESTAMPTZ '{lo}' AND time < TIMESTAMPTZ '{hi}'"""
    )
    con.execute(
        f"""COPY (
              SELECT s.m, r.root, i.id, i.type, i.deleted, i.dead, i.parent, i.kids, i.time, i.score,
                     i.descendants, i.url, i.title, i.text
              FROM {_src(source_files(todo[0], _add_months(todo[-1], LATE_COMMENT_MONTHS)))} i
              JOIN read_parquet('{ROOTS}') r ON i.id = r.id
              JOIN s ON r.root = s.root
              WHERE i.type IN (1, 2)
            ) TO '{raw_dir}' (FORMAT parquet, PARTITION_BY (m), OVERWRITE_OR_IGNORE)"""
    )
    print(f"threads: gathered {len(todo)} months in {time.time() - t0:.0f}s; rendering with {workers} workers", flush=True)
    stats = []
    jobs = [(m, DERIVED, BLOCKS, BLOCKIDS) for m in todo]
    ex = ProcessPoolExecutor(max_workers=workers) if workers > 1 else None
    try:
        for st in (ex.map(_build_month, jobs) if ex else map(_build_month, jobs)):
            stats.append(st)
            print(
                f"  {st['month']}: {st['stories']:,} stories, {st['comments']:,} comments, "
                f"{st['est_tokens'] / 1e6:,.1f}M est tokens, {st['truncated']} truncated",
                flush=True,
            )
    finally:
        if ex:
            ex.shutdown()
    print(f"threads: done in {time.time() - t0:.0f}s", flush=True)
    return stats


# ---------------------------------------------------------------- 3. windows

_HDR = re.compile(r"^#[SC] (\d+)", re.M)


def _pieces(block: dict, target: int):
    """Yield (text, est_tokens) pieces of a block, each <= target unless a single subtree is bigger."""
    if block["est_tokens"] <= target or not block["sub_offsets"]:
        yield block["text"], block["est_tokens"]
        return
    text, head = block["text"], block["text"][: block["head_chars"]]
    offs = list(block["sub_offsets"]) + [len(text) + 1]
    cur, cur_tok = [], block["head_tokens"]
    for i, tok in enumerate(block["sub_tokens"]):
        sub = text[offs[i] : offs[i + 1] - 1]
        if cur and cur_tok + tok > target:
            yield head + "\n" + "\n".join(cur), cur_tok
            cur, cur_tok = [], block["head_tokens"]
        cur.append(sub)
        cur_tok += tok
    if cur:
        yield head + "\n" + "\n".join(cur), cur_tok


def windows(first: str, last: str, target: int, name: str | None = None) -> Path:
    name = name or f"{first}_{last}_{target // 1000}k"
    out = WINDOWS / name
    (out / "ids").mkdir(parents=True, exist_ok=True)
    months = _months(first, last)
    missing = [m for m in months if not (BLOCKS / f"{m}.parquet").exists()]
    if missing:
        raise RuntimeError(f"missing blocks for {missing}; run `hns pack threads` first")
    cctx = zstandard.ZstdCompressor(level=10)
    con = _con()
    con.execute(f"CREATE TABLE b AS SELECT * FROM read_parquet([{', '.join(repr(str(BLOCKIDS / f'{m}.parquet')) for m in months)}])")
    rows: list[dict] = []
    cur: list[str] = []
    cur_tok = 0
    split_threads = 0

    def ts(e):
        return datetime.fromtimestamp(e, tz=timezone.utc) if e is not None else None

    def flush():
        nonlocal cur, cur_tok
        if not cur:
            return
        wid = f"w{len(rows) + 1:04d}"
        body = "\n".join(cur)
        ids = sorted({int(x) for x in _HDR.findall(body)})
        con.execute("CREATE OR REPLACE TEMP TABLE wi AS SELECT unnest(?::UINTEGER[]) AS id", [ids])
        idt = con.sql("SELECT b.id, b.type, b.time, b.root FROM wi JOIN b USING (id) ORDER BY b.id").to_arrow_table()
        if idt.num_rows != len(ids):
            raise RuntimeError(f"{wid}: {len(ids) - idt.num_rows} ids missing from blockids")
        pq.write_table(idt, out / "ids" / f"{wid}.parquet", compression="zstd")
        st = con.execute(
            """SELECT min(time) FILTER (WHERE type = 1), max(time) FILTER (WHERE type = 1),
                      quantile_cont(epoch(time), [0.05, 0.5, 0.95]) FILTER (WHERE type = 2),
                      count(*) FILTER (WHERE type = 1), count(*) FILTER (WHERE type = 2)
               FROM wi JOIN b USING (id)"""
        ).fetchone()
        header = (
            f"# Hacker News window {wid} | stories {st[0]:%Y-%m-%d} → {st[1]:%Y-%m-%d} | "
            f"{st[3]:,} stories, {st[4]:,} comments"
        )
        text = header + "\n" + body + "\n"
        (out / f"{wid}.txt.zst").write_bytes(cctx.compress(text.encode()))
        q = st[2] or [None, None, None]
        rows.append(
            {
                "window_id": wid,
                "story_time_min": st[0],
                "story_time_max": st[1],
                "comment_time_p5": ts(q[0]),
                "comment_time_p50": ts(q[1]),
                "comment_time_p95": ts(q[2]),
                "n_stories": st[3],
                "n_comments": st[4],
                "est_tokens": cur_tok + ntok(header) + 1,
                "real_tokens": None,
                "sha256": hashlib.sha256(text.encode()).hexdigest(),
            }
        )
        cur, cur_tok = [], 0

    t0 = time.time()
    for month in months:
        for b in pq.read_table(BLOCKS / f"{month}.parquet").to_pylist():
            if b["est_tokens"] > target:
                split_threads += 1
            for piece, tok in _pieces(b, target):
                if cur and cur_tok + tok > target:
                    flush()
                cur.append(piece)
                cur_tok += tok
    flush()

    pq.write_table(pa.Table.from_pylist(rows), out / "manifest.parquet")
    meta = {"first": first, "last": last, "target": target, "windows": len(rows), "split_threads": split_threads,
            "est_tokens": sum(r["est_tokens"] for r in rows), "built_at": datetime.now(timezone.utc).isoformat()}
    (out / "pack.json").write_text(json.dumps(meta, indent=2))
    print(f"windows: {len(rows)} windows, {meta['est_tokens'] / 1e6:,.0f}M est tokens, {split_threads} split threads "
          f"-> {out} in {time.time() - t0:.0f}s", flush=True)
    return out


def read_window(name: str, wid: str) -> str:
    return zstandard.ZstdDecompressor().decompress((WINDOWS / name / f"{wid}.txt.zst").read_bytes()).decode()

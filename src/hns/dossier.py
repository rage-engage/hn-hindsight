"""Deterministic backbone for the long-context tasks (LONG_CONTEXT §3: select, never summarize).

1. `items`: explode rendered threads into one row per story/comment with clean text
   -> data/derived/items/<month>.parquet (id, kind, parent, root, time, text).
2. `mentions`: one keyword pass with the Judge's canonical aliases
   -> data/derived/mentions/<month>.parquet (id, entity). Also feeds race series and
   the yearly count tables for L2.
3. Subject dossiers (L1-L3) are built from items + mentions + cue patterns.
"""

from __future__ import annotations

import re
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from hns.pack import BLOCKIDS, BLOCKS, DERIVED, _months

ITEMS = DERIVED / "items"
MENTIONS = DERIVED / "mentions"

_ITEM = re.compile(r"^#([SC]) (\d+)(?: \^(\d+))? \| ?", re.M)


def explode_month(month: str, force: bool = False) -> tuple[str, int]:
    out = ITEMS / f"{month}.parquet"
    src = BLOCKS / f"{month}.parquet"
    if not src.exists():
        return month, -1
    if out.exists() and not force and out.stat().st_mtime >= src.stat().st_mtime:
        return month, 0
    times = {r["id"]: r["time"] for r in pq.read_table(BLOCKIDS / f"{month}.parquet", columns=["id", "time"]).to_pylist()}
    rows = {"id": [], "kind": [], "parent": [], "root": [], "time": [], "text": []}
    seen: set[int] = set()
    for b in pq.read_table(src, columns=["root", "text"]).to_pylist():
        text = b["text"]
        ms = list(_ITEM.finditer(text))
        for k, m in enumerate(ms):
            i = int(m.group(2))
            if i in seen:  # split threads repeat the story header
                continue
            seen.add(i)
            end = ms[k + 1].start() if k + 1 < len(ms) else len(text)
            kind = m.group(1)
            body = text[m.start():end].rstrip("\n") if kind == "S" else text[m.end():end].rstrip("\n")
            rows["id"].append(i)
            rows["kind"].append(kind)
            rows["parent"].append(int(m.group(3)) if m.group(3) else None)
            rows["root"].append(b["root"])
            rows["time"].append(times.get(i))
            rows["text"].append(body)
    ITEMS.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    schema = pa.schema([("id", pa.int64()), ("kind", pa.string()), ("parent", pa.int64()), ("root", pa.int64()),
                        ("time", pa.timestamp("us", tz="UTC")), ("text", pa.string())])
    pq.write_table(pa.table(rows, schema=schema), tmp, compression="zstd")
    tmp.replace(out)
    return month, len(rows["id"])


def items(first: str, last: str, workers: int = 6, force: bool = False) -> None:
    t0 = time.time()
    months = _months(first, last)
    with ProcessPoolExecutor(workers) as ex:
        for month, n in ex.map(explode_month, months, [force] * len(months)):
            if n:
                print(f"{month}: {n:,} items" if n > 0 else f"{month}: no blocks", flush=True)
    print(f"items {first} → {last} in {time.time() - t0:.0f}s", flush=True)


def items_glob() -> str:
    return str(ITEMS / "*.parquet")



# ---------------------------------------------------------------- 2. mentions


def _alt(phrases: list[str]) -> str:
    phrases = sorted({p for p in phrases if p and len(p) >= 2}, key=len, reverse=True)
    return "|".join(re.escape(p) for p in phrases)


_URL_TOKENS = {"http", "https", "www", "com", "org", "html"}
_KEEP_SHORT = {"js", "c#", "f#", "go"}
# Dictionary words that on HN almost always mean the technology, so they stay case-insensitive.
_SAFE_LOWER = {
    "python", "ruby", "rust", "perl", "java", "kotlin", "dart", "git", "vim", "emacs", "linux", "wiki", "claude",
    "gemini", "llama", "mistral", "docker", "bitcoin", "ethereum", "android", "chrome", "firefox", "safari",
    "opera", "unity", "redis", "flask", "django", "rails", "elixir", "erlang", "haskell", "clojure", "lisp",
    "fortran", "cobol", "pascal", "ada", "prolog", "smalltalk", "slack", "zoom", "discord", "tesla", "uber",
    "netflix", "spotify", "dropbox", "twitter", "reddit", "copilot", "cursor", "sora", "grok", "whisper",
}


def sanitize_aliases(e: dict) -> dict:
    """Make the Judge's aliases safe for keyword search (deterministic, documented in PLAN.md).

    - drop 1-2 character aliases (except a few unambiguous ones) and URL tokens;
    - an alias that is an ordinary English word is kept only if it is the entity's own name,
      and then only as a case-sensitive, capitalized alias ("Ruby", "Scheme", "Dart").
    """
    from hns.guards import _dictionary

    d = _dictionary()
    name = e.get("name", "")
    ci, cs = [], list(e.get("case_sensitive_aliases", []))
    for a in e.get("aliases", []):
        al = a.lower().strip()
        if not al or al in _URL_TOKENS or (len(al) <= 2 and al not in _KEEP_SHORT):
            continue
        if " " not in al and al in d and al not in _SAFE_LOWER:
            if al == name.lower() or al == e.get("id"):
                cs.append(name if name.lower() == al else al.capitalize())
            continue
        ci.append(al)
    cs = {c for c in cs if len(c) >= 2 and not (len(c) <= 3 and c.lower() in d and c.lower() not in _KEEP_SHORT
                                                 and c.lower() != name.lower())}
    return {**e, "aliases": sorted(set(ci)), "case_sensitive_aliases": sorted(cs)}


def alias_maps(entities: list[dict]) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, list[str]]]:
    """(lowercase alias -> entity ids, case-sensitive alias -> entity ids, entity -> exclude phrases)."""
    ci: dict[str, set[str]] = {}
    cs: dict[str, set[str]] = {}
    ex: dict[str, list[str]] = {}
    for e in map(sanitize_aliases, entities):
        for a in e.get("aliases", []):
            ci.setdefault(a.lower().strip(), set()).add(e["id"])
        for a in e.get("case_sensitive_aliases", []):
            cs.setdefault(a.strip(), set()).add(e["id"])
        if e.get("exclude_phrases"):
            ex[e["id"]] = [p.lower() for p in e["exclude_phrases"] if p.strip()]
    return ci, cs, ex


def tag_month(month: str, entities: list[dict], out_dir: Path, con=None) -> int:
    """(id, entity, n) for every story/comment in the month that names an entity."""
    import duckdb

    src = ITEMS / f"{month}.parquet"
    if not src.exists():
        return -1
    ci, cs, ex = alias_maps(entities)
    con = con or duckdb.connect()
    parts = []
    if ci:
        pat = r"\b(" + _alt(list(ci)) + r")\b"
        parts.append(f"SELECT id, unnest(regexp_extract_all(lower(text), '{pat.replace(chr(39), chr(39) * 2)}', 1)) AS a, 0 AS cs FROM read_parquet('{src}')")
    if cs:
        pat = r"\b(" + _alt(list(cs)) + r")\b"
        parts.append(f"SELECT id, unnest(regexp_extract_all(text, '{pat.replace(chr(39), chr(39) * 2)}', 1)) AS a, 1 AS cs FROM read_parquet('{src}')")
    if not parts:
        return 0
    hits = con.execute(f"SELECT id, a, cs, count(*) n FROM ({' UNION ALL '.join(parts)}) GROUP BY 1, 2, 3").fetchall()
    agg: dict[tuple[int, str], int] = {}
    for i, a, is_cs, n in hits:
        for ent in (cs if is_cs else ci).get(a if is_cs else a.lower(), ()):
            agg[(i, ent)] = agg.get((i, ent), 0) + n
    # exclude phrases: drop an entity from an item when its exclude phrases occur at least as often as its aliases
    if ex and agg:
        ids_with_ex = sorted({i for (i, ent) in agg if ent in ex})
        if ids_with_ex:
            con.register("_ids", pa.table({"id": ids_with_ex}))
            texts = dict(con.execute(f"SELECT t.id, lower(t.text) FROM read_parquet('{src}') t JOIN _ids USING (id)").fetchall())
            for (i, ent), n in list(agg.items()):
                if ent in ex and sum(texts.get(i, "").count(p) for p in ex[ent]) >= n:
                    del agg[(i, ent)]
    out_dir.mkdir(parents=True, exist_ok=True)
    tbl = pa.table({"id": [k[0] for k in agg], "entity": [k[1] for k in agg], "n": list(agg.values())},
                   schema=pa.schema([("id", pa.int64()), ("entity", pa.string()), ("n", pa.int64())]))
    tmp = out_dir / f"{month}.parquet.tmp"
    pq.write_table(tbl, tmp, compression="zstd")
    tmp.replace(out_dir / f"{month}.parquet")
    return len(agg)


def _tag_worker(args) -> tuple[str, int]:
    month, entities, out_dir = args
    return month, tag_month(month, entities, out_dir)


def mentions(catalog_path: Path, first: str, last: str, workers: int = 6, name: str | None = None) -> Path:
    import json

    cat = json.loads(Path(catalog_path).read_text())
    out_dir = MENTIONS / (name or Path(catalog_path).stem)
    t0 = time.time()
    months = _months(first, last)
    with ProcessPoolExecutor(workers) as ex:
        for month, n in ex.map(_tag_worker, [(m, cat["entities"], out_dir) for m in months]):
            print(f"{month}: {n:,} item-entity mentions" if n >= 0 else f"{month}: no items", flush=True)
    print(f"mentions -> {out_dir} in {time.time() - t0:.0f}s", flush=True)
    return out_dir


def yearly_table(mentions_name: str, entities: list[dict]) -> str:
    """Deterministic table for the Judge: comments mentioning each entity per year, and per 10k comments."""
    import duckdb

    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    tot = dict(con.execute(f"SELECT year(time), count(*) FROM read_parquet('{ITEMS}/*.parquet') WHERE kind = 'C' GROUP BY 1").fetchall())
    rows = con.execute(
        f"""SELECT m.entity, year(i.time) y, count(*) FROM read_parquet('{MENTIONS / mentions_name}/*.parquet') m
            JOIN read_parquet('{ITEMS}/*.parquet') i USING (id) WHERE i.kind = 'C' GROUP BY 1, 2"""
    ).fetchall()
    counts: dict[str, dict[int, int]] = {}
    for ent, y, n in rows:
        counts.setdefault(ent, {})[y] = n
    years = sorted(tot)
    lines = ["Comments per year (all HN): " + " ".join(f"{y}:{tot[y]}" for y in years),
             "id | name | kind | comments mentioning it per year, as year:count(per 10k comments)"]
    for e in entities:
        c = counts.get(e["id"], {})
        cells = " ".join(f"{y}:{c[y]}({c[y] / tot[y] * 1e4:.1f})" for y in years if c.get(y))
        lines.append(f"{e['id']} | {e['name']} | {e['kind']} | {cells or '-'}")
    return "\n".join(lines)

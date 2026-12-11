"""Phase 0 API probes: basics, caching, concurrent-cache, rate limits.

Results go to runs/probe/<name>.json. The prefixes are real HN comments (crudely cleaned)
in the same `#C id ^parent | text` layout the packer will use, so every probe call is
also a tokenizer calibration point (Savant prompt_tokens vs. tiktoken o200k estimate).
"""

from __future__ import annotations

import asyncio
import html
import json
import re
import statistics
import time
from pathlib import Path

import duckdb
import tiktoken

from hns.client import CallResult, SavantError, chat, new_http, window_messages
from hns.config import RAW, RUNS

OUT = RUNS / "probe"
SYSTEM = "You are a careful analyst of Hacker News discussions."
_enc = tiktoken.get_encoding("o200k_base")


def ntok(s: str) -> int:
    return len(_enc.encode(s, disallowed_special=()))


def _crude_clean(t: str | None) -> str:
    if not t:
        return ""
    t = re.sub(r"<p>", "\n", t)
    t = re.sub(r"<[^>]+>", "", t)
    return html.unescape(t).strip()


def hn_blocks(month: str, n_blocks: int, block_tokens: int) -> list[str]:
    """Consecutive, non-overlapping blocks of ~block_tokens of real HN text from one month."""
    year = month[:4]
    f = RAW / "data" / year / f"{month}.parquet"
    rows = duckdb.sql(
        f"""select id, type, parent, title, text from read_parquet('{f}')
            where coalesce(deleted,0)=0 and coalesce(dead,0)=0 and type in (1,2) order by id"""
    ).fetchall()
    blocks, cur, cur_tok = [], [], 0
    for id_, typ, parent, title, text in rows:
        if typ == 1:
            line = f"#S {id_} | {_crude_clean(title)}"
        else:
            line = f"#C {id_} ^{parent} | {_crude_clean(text)}"
        k = ntok(line) + 1
        cur.append(line)
        cur_tok += k
        if cur_tok >= block_tokens:
            blocks.append("\n".join(cur))
            cur, cur_tok = [], 0
            if len(blocks) == n_blocks:
                break
    if len(blocks) < n_blocks:
        raise RuntimeError(f"{month}: only {len(blocks)} blocks of {block_tokens} tokens")
    return blocks


def _msgs(prefix: str, suffix: str) -> list[dict]:
    """Production layout (window as its own user message)."""
    return window_messages(prefix, suffix, SYSTEM)


def _msgs_single(prefix: str, suffix: str) -> list[dict]:
    """The original layout from SPEC §5.2: window + instructions in one user message. Never caches."""
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prefix + "\n\n---\n" + suffix}]


def _est(messages: list[dict]) -> int:
    return sum(ntok(m["content"]) for m in messages)


def _row(r: CallResult, **extra) -> dict:
    return {
        "prompt_tokens": r.prompt_tokens,
        "cached_tokens": r.cached_tokens,
        "completion_tokens": r.completion_tokens,
        "reasoning_tokens": r.reasoning_tokens,
        "finish_reason": r.finish_reason,
        "ttft_s": round(r.ttft_s, 2) if r.ttft_s is not None else None,
        "ttfc_s": round(r.ttfc_s, 2) if r.ttfc_s is not None else None,
        "latency_s": round(r.latency_s, 2),
        "upstream_ms": r.upstream_ms,
        "content": (r.content or "")[:300],
        **extra,
    }


def _save(name: str, data) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / f"{name}.json"
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    return p


# ---------------------------------------------------------------- basic


async def basic() -> dict:
    out: dict = {}
    async with new_http() as http:
        # 1. Structured output with a strict JSON Schema.
        schema = {
            "type": "json_schema",
            "json_schema": {
                "name": "probe",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "capital": {"type": "string"},
                        "population_millions": {"type": "number"},
                        "languages": {"type": "array", "items": {"type": "string"}},
                        "bucket": {"type": "string", "enum": ["A1", "B1", "C4"]},
                    },
                    "required": ["capital", "population_millions", "languages", "bucket"],
                    "additionalProperties": False,
                },
            },
        }
        r = await chat(
            http,
            [{"role": "user", "content": "Capital of Japan, population in millions, main languages. Set bucket to B1."}],
            max_tokens=4000,
            reasoning_effort="low",
            response_format=schema,
            meta={"pass": "probe", "label": "json_schema"},
        )
        obj = r.parsed()
        out["json_schema"] = _row(r, parsed=obj, keys_ok=set(obj) == {"capital", "population_millions", "languages", "bucket"})

        # 2. reasoning_effort values.
        q = (
            "A bat and a ball cost $1.10 in total. The bat costs $1.00 more than the ball. "
            "How much is the ball? Also: how many primes are there below 100? Answer in one line."
        )

        async def eff(e: str):
            try:
                r = await chat(
                    http, [{"role": "user", "content": q}], max_tokens=20000, reasoning_effort=e,
                    meta={"pass": "probe", "label": f"effort_{e}"}, max_attempts=1,
                )
                return e, _row(r)
            except SavantError as err:
                return e, {"error": str(err)[:400], "status": err.status}

        for e, row in await asyncio.gather(*(eff(e) for e in ["low", "high", "max", "none", "medium"])):
            out[f"effort_{e}"] = row

        # 3. Truncation behavior: tiny max_tokens with reasoning on.
        r = await chat(
            http, [{"role": "user", "content": "Prove that there are infinitely many primes, step by step."}],
            max_tokens=40, reasoning_effort="high", meta={"pass": "probe", "label": "truncation"},
        )
        out["truncation"] = _row(r, content_is_null=r.content is None)
    _save("basic", out)
    return out


# ---------------------------------------------------------------- cache


async def cache(block_tokens: int = 200_000, gaps: tuple[int, ...] = (0, 60, 300, 900, 1800)) -> dict:
    """Same prefix, different suffixes, at growing gaps after the previous call finished.
    Production layout + prompt_cache_key."""
    prefix = hn_blocks("2012-05", 1, block_tokens)[0]
    out: dict = {"block_tokens": block_tokens, "calls": []}
    async with new_http() as http:
        suffixes = ["How many lines start with '#C'? Give a rough guess, one number only."] + [
            f"Name one programming language mentioned above (probe {i}). One word only." for i in range(len(gaps))
        ]
        last_end = None
        for i, suffix in enumerate(suffixes):
            gap = 0 if i == 0 else gaps[i - 1]
            if last_end is not None:
                await asyncio.sleep(max(0.0, gap - (time.monotonic() - last_end)))
            m = _msgs(prefix, suffix)
            r = await chat(http, m, max_tokens=2000, reasoning_effort="low", cache_key="probe-ttl-2012-05",
                           meta={"pass": "probe", "label": f"cache_{i}"})
            last_end = time.monotonic()
            row = _row(r, call=i, gap_s=None if i == 0 else gap, est_tokens=_est(m))
            out["calls"].append(row)
            print(json.dumps({k: row[k] for k in ("call", "gap_s", "prompt_tokens", "cached_tokens", "ttft_s", "latency_s")}), flush=True)
            _save("cache", out)
    return out


async def cache_concurrent(block_tokens: int = 200_000) -> dict:
    """Does a cache entry exist for calls sent *while* the first is still running?
    A: 3 simultaneous calls on a fresh prefix. B: 1 call, then 2 simultaneous after it finishes."""
    pa, pb = hn_blocks("2012-06", 2, block_tokens)
    out: dict = {}
    async with new_http() as http:
        async def go(prefix, i, label):
            m = _msgs(prefix, f"Name one company mentioned above (shard {i}). One word only.")
            r = await chat(http, m, max_tokens=2000, reasoning_effort="low", cache_key=f"probe-{label[:4]}",
                           meta={"pass": "probe", "label": label})
            return _row(r, shard=i)

        out["A_simultaneous_3"] = list(await asyncio.gather(*(go(pa, i, "cc_A") for i in range(3))))
        first = await go(pb, 0, "cc_B0")
        rest = await asyncio.gather(*(go(pb, i, "cc_B") for i in (1, 2)))
        out["B_one_then_two"] = [first, *rest]
    _save("cache_concurrent", out)
    return out


# ---------------------------------------------------------------- rate


async def rate(levels: tuple[int, ...] = (1, 4, 8, 16), block_tokens: int = 200_000) -> dict:
    """Concurrency ramp on distinct (uncached) ~200K-token prefixes. 429s are not retried."""
    blocks = hn_blocks("2013-03", sum(levels), block_tokens)
    out: dict = {"block_tokens": block_tokens, "levels": []}
    idx = 0
    async with new_http(max_conns=max(levels) + 4) as http:
        for n in levels:
            batch, idx = blocks[idx : idx + n], idx + n

            async def one(prefix: str, i: int):
                m = _msgs(prefix, f"How many distinct story IDs (^parents) appear above? Rough guess, one number. (r{n}.{i})")
                return await chat(
                    http, m, max_tokens=1500, reasoning_effort="low", max_attempts=1,
                    meta={"pass": "probe", "label": f"rate_{n}"},
                )

            t0 = time.monotonic()
            res = await asyncio.gather(*(one(b, i) for i, b in enumerate(batch)), return_exceptions=True)
            wall = time.monotonic() - t0
            ok = [r for r in res if isinstance(r, CallResult)]
            errs = [r for r in res if not isinstance(r, CallResult)]
            toks = sum(r.prompt_tokens for r in ok)
            lat = [r.latency_s for r in ok]
            ttft = [r.ttft_s for r in ok if r.ttft_s is not None]
            row = {
                "concurrency": n,
                "ok": len(ok),
                "errors": [{"status": getattr(e, "status", None), "error": str(e)[:300]} for e in errs],
                "wall_s": round(wall, 1),
                "prompt_tokens": toks,
                "cached_tokens": sum(r.cached_tokens for r in ok),
                "tokens_per_min": round(toks / wall * 60) if wall else None,
                "latency_p50": round(statistics.median(lat), 1) if lat else None,
                "latency_max": round(max(lat), 1) if lat else None,
                "ttft_p50": round(statistics.median(ttft), 1) if ttft else None,
                "ttft_max": round(max(ttft), 1) if ttft else None,
                "est_vs_real": round(sum(_est(_msgs(b, "x")) for b in batch[: len(ok)]) / toks, 4) if toks else None,
            }
            out["levels"].append(row)
            print(json.dumps({k: v for k, v in row.items() if k != "errors"} | {"n_errors": len(errs)}), flush=True)
            _save("rate", out)
    return out


async def cache_layout(block_tokens: int = 100_000, wait_s: float = 15.0) -> dict:
    """Which prompt layouts get cache hits? Each variant: call, wait, call again with a new suffix.
    Every variant uses its own fresh prefix so they can't share entries."""
    blocks = hn_blocks("2014-03", 5, block_tokens)
    out: dict = {}

    def single(prefix, suffix):  # our original layout: window + instructions in one user message
        return _msgs_single(prefix, suffix), {}

    def split_user(prefix, suffix):  # window in its own user message, instructions in a second one
        return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prefix},
                {"role": "user", "content": suffix}], {}

    def in_system(prefix, suffix):  # window inside the system message
        return [{"role": "system", "content": SYSTEM + "\n\n" + prefix}, {"role": "user", "content": suffix}], {}

    def identical(prefix, suffix):  # the exact same request twice
        return _msgs_single(prefix, "Name one company mentioned above. One word only."), {}

    def cache_key(prefix, suffix):  # OpenAI-style opt-in parameter
        return _msgs_single(prefix, suffix), {"prompt_cache_key": "hns-probe-layout"}

    variants = {"single_msg": single, "split_user": split_user, "in_system": in_system,
                "identical_request": identical, "prompt_cache_key": cache_key}

    async with new_http() as http:
        async def run(name, fn, prefix):
            rows = []
            for i in range(2):
                m, extra = fn(prefix, f"Name one company mentioned above (variant {name}, call {i}). One word only.")
                try:
                    r = await chat(http, m, max_tokens=2000, reasoning_effort="low", max_attempts=2,
                                   meta={"pass": "probe", "label": f"layout_{name}_{i}"}, extra_body=extra)
                    rows.append(_row(r, call=i))
                except SavantError as e:
                    rows.append({"call": i, "error": str(e)[:300], "status": e.status})
                if i == 0:
                    await asyncio.sleep(wait_s)
            return name, rows

        for name, rows in await asyncio.gather(*(run(n, f, b) for (n, f), b in zip(variants.items(), blocks))):
            out[name] = rows
    _save("cache_layout", out)
    return out


async def cache_tpm(block_tokens: int = 1_000_000, n_calls: int = 9, concurrency: int = 9,
                    month: str = "2015-03") -> dict:
    """Do cached tokens count toward the 5M input-tokens/min and 5M concurrent-input limits?
    Warm one prefix, then at the start of the next clock minute fire n_calls x block_tokens at once."""
    prefix = hn_blocks(month, 1, block_tokens)[0]
    key = f"probe-cache-tpm-{month}"
    out: dict = {"block_tokens": block_tokens, "n_calls": n_calls, "concurrency": concurrency}
    sem = asyncio.Semaphore(concurrency)
    async with new_http() as http:
        warm = await chat(http, _msgs(prefix, "One word: name a company above."), max_tokens=2000,
                          reasoning_effort="low", cache_key=key, meta={"pass": "probe", "label": "ctpm_warm"})
        out["warm"] = _row(warm)
        await asyncio.sleep(60.5 - time.time() % 60)  # fire right after a minute boundary

        async def one(i):
            async with sem:
                t = time.monotonic() - t0
                try:
                    r = await chat(http, _msgs(prefix, f"One word: name a product above ({i})."), max_tokens=2000,
                                   reasoning_effort="low", cache_key=key, max_attempts=1,
                                   meta={"pass": "probe", "label": "ctpm"})
                    return {"i": i, "sent_at_s": round(t, 1), **_row(r)}
                except SavantError as e:
                    return {"i": i, "sent_at_s": round(t, 1), "status": e.status, "error": str(e)[:300]}

        t0 = time.monotonic()
        rows = await asyncio.gather(*(one(i) for i in range(n_calls)))
        out["wall_s"] = round(time.monotonic() - t0, 1)
        out["calls"] = rows
        ok = [r for r in rows if "error" not in r]
        out["summary"] = {
            "ok": len(ok),
            "errors": sorted({r["error"][:160] for r in rows if "error" in r}),
            "prompt_tokens": sum(r["prompt_tokens"] for r in ok),
            "cached_tokens": sum(r["cached_tokens"] for r in ok),
        }
    _save("cache_tpm", out)
    return out


WINDOW_PROBE_TASK = (
    "Task: list the 40 most-discussed topics in the window above. For each, give a short topic name "
    "and 2 comment IDs (from `#C <id>` lines) that discuss it. Return JSON only."
)
WINDOW_PROBE_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "topics",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "topics": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"topic": {"type": "string"}, "evidence_ids": {"type": "array", "items": {"type": "integer"}}},
                        "required": ["topic", "evidence_ids"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["topics"],
            "additionalProperties": False,
        },
    },
}


async def windows_probe(name: str, wids: list[str], effort: str = "low") -> dict:
    """Send real packed windows concurrently: calibration (est vs real tokens), TTFT, total time,
    output speed, and evidence-ID validity. Records real_tokens back into the pack manifest."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    from hns.pack import WINDOWS, read_window

    man_path = WINDOWS / name / "manifest.parquet"
    man = pq.read_table(man_path).to_pylist()
    est = {r["window_id"]: r["est_tokens"] for r in man}
    out: dict = {"pack": name, "effort": effort, "windows": []}
    async with new_http() as http:
        async def one(wid: str):
            text = read_window(name, wid)
            ids = {int(x) for x in re.findall(r"^#C (\d+)", text, re.M)}
            m = window_messages(text, WINDOW_PROBE_TASK, SYSTEM)
            t0 = time.monotonic()
            try:
                r = await chat(http, m, max_tokens=60_000, reasoning_effort=effort, response_format=WINDOW_PROBE_SCHEMA,
                               cache_key=f"{name}:{wid}", est_prompt_tokens=est[wid], max_attempts=3,
                               meta={"pass": "probe", "window": wid, "label": f"window_probe:{name}"})
            except SavantError as e:
                return {"window": wid, "error": str(e)[:300], "status": e.status, "wall_s": round(time.monotonic() - t0, 1)}
            cited = [i for t in (r.parsed().get("topics", []) if r.content else []) for i in t["evidence_ids"]]
            gen_s = (r.latency_s - r.ttft_s) if r.ttft_s is not None else None
            return {
                "window": wid,
                "est_tokens": est[wid],
                "real_prompt_tokens": r.prompt_tokens,
                "est_over_real": round(est[wid] / r.prompt_tokens, 4),
                "cached_tokens": r.cached_tokens,
                "completion_tokens": r.completion_tokens,
                "reasoning_tokens": r.reasoning_tokens,
                "ttft_s": round(r.ttft_s, 1) if r.ttft_s else None,
                "latency_s": round(r.latency_s, 1),
                "output_tok_per_s": round(r.completion_tokens / gen_s, 1) if gen_s else None,
                "finish_reason": r.finish_reason,
                "cited_ids": len(cited),
                "cited_ids_valid": sum(i in ids for i in cited),
            }

        t0 = time.monotonic()
        out["windows"] = list(await asyncio.gather(*(one(w) for w in wids)))
        out["wall_s"] = round(time.monotonic() - t0, 1)
    real = {w["window"]: w["real_prompt_tokens"] for w in out["windows"] if "real_prompt_tokens" in w}
    if real:
        for r in man:
            if r["window_id"] in real:
                r["real_tokens"] = real[r["window_id"]]
        pq.write_table(pa.Table.from_pylist(man), man_path)
    _save(f"windows_{name}_{'_'.join(wids)}", out)
    return out


PROBES = {
    "cache_tpm": cache_tpm,
    "basic": basic,
    "cache": cache,
    "cache_concurrent": cache_concurrent,
    "cache_layout": cache_layout,
    "rate": rate,
}

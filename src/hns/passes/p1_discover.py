"""P1 Discover: one call per window, validated, filtered by the content rules, stored atomically.

Output: runs/p1/<pack>/<wid>.json (normalized, filtered) and runs/p1/<pack>/raw/<wid>.json
(the model's JSON as returned). A window is skipped when its output exists with the same
window sha256 and schema version, so runs are resumable and idempotent.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pyarrow.parquet as pq

from hns import guards
from hns.client import SavantError, chat, window_messages
from hns.config import RUNS
from hns.pack import LATE_COMMENT_MONTHS, TOKENS_PER_REAL, WINDOWS, _add_months, _con, _src, enc, read_window, source_files
from hns.prompts import p1 as prompt
from hns.schemas import p1 as schema

OUT = RUNS / "p1"
MAX_TOKENS = 120_000
MAX_TOKENS_RETRY = 250_000
GAP_THREAD_TOKENS = 1_500  # per missing story in a gap-fill call


def out_dir(pack: str) -> Path:
    return OUT / pack


def _write_atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    os.replace(tmp, path)


# ---------------------------------------------------------------- window facts


@dataclass
class WindowInfo:
    pack: str
    wid: str
    sha256: str
    est_tokens: int
    story_ids: set[int]
    ids: set[int]
    root: dict[int, int]
    n_comments: int
    handles: set[str] = field(default_factory=set)

    @property
    def real_tokens_est(self) -> int:
        return int(self.est_tokens / TOKENS_PER_REAL)


def manifest(pack: str) -> dict[str, dict]:
    return {r["window_id"]: r for r in pq.read_table(WINDOWS / pack / "manifest.parquet").to_pylist()}


def window_info(pack: str, wid: str, man: dict[str, dict] | None = None, handles: bool = True) -> WindowInfo:
    man = man or manifest(pack)
    row = man[wid]
    ids_path = WINDOWS / pack / "ids" / f"{wid}.parquet"
    t = pq.read_table(ids_path, columns=["id", "type", "root", "time"]).to_pylist()
    info = WindowInfo(
        pack=pack,
        wid=wid,
        sha256=row["sha256"],
        est_tokens=row["est_tokens"],
        story_ids={r["id"] for r in t if r["type"] == 1},
        ids={r["id"] for r in t},
        root={r["id"]: r["root"] for r in t},
        n_comments=sum(r["type"] == 2 for r in t),
    )
    if handles:
        info.handles = window_handles(ids_path, min(r["time"] for r in t), max(r["time"] for r in t))
    return info


def window_handles(ids_path: Path, tmin, tmax) -> set[str]:
    """Author handles of the window's items, lowercased. Local only: never sent anywhere."""
    # ids files of AI-selection packs carry the story time for every item, so look 2 months past it
    files = source_files(f"{tmin:%Y-%m}", _add_months(f"{tmax:%Y-%m}", LATE_COMMENT_MONTHS))
    con = _con()
    rows = con.execute(
        f"""SELECT DISTINCT lower(s."by") FROM {_src(files)} s
            WHERE s.id IN (SELECT id FROM read_parquet('{ids_path}')) AND s."by" <> ''"""
    ).fetchall()
    return {r[0] for r in rows}


# ---------------------------------------------------------------- schema check


def check_schema(obj, sch: dict, path: str = "$") -> list[str]:
    """Minimal JSON Schema check for the subset we use (object/array/string/integer/enum)."""
    t = sch.get("type")
    if t == "object":
        if not isinstance(obj, dict):
            return [f"{path}: not an object"]
        errs = [f"{path}: missing {k}" for k in sch.get("required", []) if k not in obj]
        if sch.get("additionalProperties") is False:
            errs += [f"{path}: extra {k}" for k in obj if k not in sch["properties"]]
        for k, sub in sch["properties"].items():
            if k in obj:
                errs += check_schema(obj[k], sub, f"{path}.{k}")
        return errs
    if t == "array":
        if not isinstance(obj, list):
            return [f"{path}: not an array"]
        errs = []
        for i, x in enumerate(obj):
            errs += check_schema(x, sch["items"], f"{path}[{i}]")
            if len(errs) > 20:
                break
        return errs
    if t == "string":
        if not isinstance(obj, str):
            return [f"{path}: not a string"]
        if "enum" in sch and obj not in sch["enum"]:
            return [f"{path}: {obj!r} not in enum"]
        return []
    if t == "integer":
        return [] if isinstance(obj, int) and not isinstance(obj, bool) else [f"{path}: not an integer"]
    if t == "number":
        return [] if isinstance(obj, (int, float)) and not isinstance(obj, bool) else [f"{path}: not a number"]
    return []


# ---------------------------------------------------------------- validate + filter


def _clean_text(s: str, info: WindowInfo, window_text_lower: str, rep: Counter) -> str:
    hits = [h for h in guards.username_hits(s, info.handles) if window_text_lower.count(h.lower()) <= 2]
    for h in set(hits):
        s = re.sub(rf"\b{re.escape(h)}\b", "[user]", s)
        rep["usernames_redacted"] += 1
    return s


def validate_filter(raw: dict, info: WindowInfo, window_text: str) -> tuple[dict, dict]:
    """Drop invalid ids, enforce C1 count-only, drop people/political entities, redact usernames."""
    rep: Counter = Counter()
    low = window_text.lower()

    # labels: valid story ids, first label wins
    labels: dict[int, dict] = {}
    for x in raw["labels"]:
        if x["id"] not in info.story_ids:
            rep["labels_bad_id"] += 1
        elif x["id"] in labels:
            rep["labels_dup"] += 1
        else:
            x["t"] = _clean_text(re.sub(r"[^a-z0-9\-]+", "-", x["t"].lower()).strip("-")[:40], info, low, rep)
            labels[x["id"]] = x
    c1_roots = {sid for sid, x in labels.items() if x["b"] == "C1"}

    def in_c1(i: int) -> bool:
        return info.root.get(i) in c1_roots

    def valid(i: int) -> bool:
        ok = i in info.ids
        if not ok:
            rep["bad_ids"] += 1
        return ok

    entities = []
    for e in raw["entities"]:
        if e["k"] in schema.DROP_KINDS:
            rep[f"entities_dropped_{e['k']}"] += 1
            continue
        if guards.is_political(e["n"], *e["al"]):
            rep["entities_dropped_political_name"] += 1
            continue
        ev = [i for i in e["ev"] if valid(i)]
        if ev and all(in_c1(i) for i in ev):
            rep["entities_dropped_c1_only"] += 1
            continue
        e["ev"] = [i for i in ev if not in_c1(i)][:3]
        if not e["ev"]:
            rep["entities_no_evidence"] += 1
        entities.append(e)

    names = {e["n"] for e in entities}
    newcomers = [n for n in raw["newcomers"] if n in names or not guards.is_political(n)]

    moments = []
    for m in raw["moments"][:10]:
        ev = [i for i in m["ev"] if valid(i) and not in_c1(i)]
        if guards.is_political(m["what"]) or (m["ev"] and not ev):
            rep["moments_dropped_political"] += 1
            continue
        m["ev"], m["what"] = ev, _clean_text(m["what"], info, low, rep)
        moments.append(m)

    def tags(key: str, text_fields: tuple[str, ...]) -> list[dict]:
        out = []
        for x in raw[key]:
            if not valid(x["cid"]):
                continue
            if in_c1(x["cid"]) or guards.is_political(x["entity"], *(x[f] for f in text_fields)):
                rep[f"{key}_dropped_c1"] += 1
                continue
            for f in text_fields:
                x[f] = _clean_text(x[f], info, low, rep)
            out.append(x)
        return out

    clean = {
        "labels": list(labels.values()),
        "meta_ids": [i for i in raw["meta_ids"] if i in info.story_ids],
        "entities": entities,
        "newcomers": newcomers,
        "moments": moments,
        "predictions": tags("predictions", ("gist",)),
        "retrospectives": tags("retrospectives", ()),
        "complaints": [dict(c, sev=min(max(c["sev"], 1), 3)) for c in tags("complaints", ("issue",))],
    }
    rep["labels"] = len(labels)
    rep["stories"] = len(info.story_ids)
    return clean, dict(rep)


def bucket_share(labels: list[dict], info: WindowInfo) -> dict:
    """Deterministic: share of stories and of comments per bucket (unlabeled stories count as `none`)."""
    lab = {x["id"]: x["b"] for x in labels}
    stories = Counter(lab.get(s, "none") for s in info.story_ids)
    comments = Counter(lab.get(info.root[i], "none") for i in info.ids if i not in info.story_ids)
    ns, nc = sum(stories.values()) or 1, sum(comments.values()) or 1
    return {
        "stories": {b: round(n / ns, 4) for b, n in stories.most_common()},
        "comments": {b: round(n / nc, 4) for b, n in comments.most_common()},
        "n_stories": dict(stories),
        "n_comments": dict(comments),
    }


# ---------------------------------------------------------------- gap fill


def gap_context(window_text: str, missing: set[int]) -> str:
    """The missing stories' own headers plus the start of each thread, from the window text."""
    parts, seen = [], set()
    for m in re.finditer(r"^#S (\d+) .*?(?=^#S |\Z)", window_text, re.M | re.S):
        sid = int(m.group(1))
        if sid in missing and sid not in seen:
            seen.add(sid)
            toks = enc().encode_ordinary(m.group(0))
            parts.append(enc().decode(toks[:GAP_THREAD_TOKENS]).rstrip())
    return "\n".join(parts)


# ---------------------------------------------------------------- one window


def is_done(out: Path, wid: str, sha256: str) -> bool:
    p = out / f"{wid}.json"
    if not p.exists():
        return False
    try:
        d = json.loads(p.read_text())
    except json.JSONDecodeError:
        return False
    return d.get("sha256") == sha256 and d.get("schema_version") == schema.SCHEMA_VERSION


def _usage(r) -> dict:
    return {
        "prompt_tokens": r.prompt_tokens,
        "cached_tokens": r.cached_tokens,
        "completion_tokens": r.completion_tokens,
        "reasoning_tokens": r.reasoning_tokens,
        "ttft_s": round(r.ttft_s, 1) if r.ttft_s else None,
        "latency_s": round(r.latency_s, 1),
        "finish_reason": r.finish_reason,
        "list_cost": round(r.list_cost, 4),
        "opus_cost": round(r.opus_cost, 4),
    }


async def run_window(
    http,
    pack: str,
    wid: str,
    *,
    effort: str = "low",
    max_tokens: int = MAX_TOKENS,
    man: dict | None = None,
    label: str | None = None,
    out: Path | None = None,
) -> dict:
    """Run P1 on one window. Returns a short status dict (also printed by the runner)."""
    t0 = time.monotonic()
    out = out or out_dir(pack)
    info = await asyncio.to_thread(window_info, pack, wid, man)
    text = await asyncio.to_thread(read_window, pack, wid)
    msgs = window_messages(text, prompt.INSTRUCTIONS, prompt.WINDOW_SYSTEM)
    meta = {"pass": "p1", "window": f"{pack}:{wid}", "schema_version": schema.SCHEMA_VERSION, "label": label}

    calls = []
    raw = None
    for cap in (max_tokens, MAX_TOKENS_RETRY):
        r = await chat(
            http, msgs, max_tokens=cap, reasoning_effort=effort, response_format=schema.RESPONSE_FORMAT,
            cache_key=f"{pack}:{wid}", est_prompt_tokens=info.real_tokens_est, meta=meta,
        )
        calls.append(_usage(r))
        if r.content is not None and r.finish_reason != "length":
            try:
                raw = json.loads(r.content)
                break
            except json.JSONDecodeError:
                pass
    if raw is None:
        raise SavantError(f"{wid}: no valid JSON after {len(calls)} calls (finish={calls[-1]['finish_reason']})")
    _write_atomic(out / "raw" / f"{wid}.json", raw)

    errs = check_schema(raw, schema.SCHEMA)
    if errs:
        raise SavantError(f"{wid}: schema errors: {errs[:5]}")

    clean, rep = validate_filter(raw, info, text)

    # Gap fill: label missing stories from their own thread starts (small, uncached, fast).
    missing = info.story_ids - {x["id"] for x in clean["labels"]}
    if missing:
        ctx = gap_context(text, set(missing))
        gm = window_messages(ctx, prompt.GAP_INSTRUCTIONS.format(ids=", ".join(map(str, sorted(missing)))), prompt.WINDOW_SYSTEM)
        g = await chat(http, gm, max_tokens=30_000, reasoning_effort="low", response_format=schema.GAP_RESPONSE_FORMAT,
                       meta=meta | {"label": "gap_fill"})
        calls.append(_usage(g) | {"gap_fill": len(missing)})
        if g.content:
            try:
                extra = json.loads(g.content).get("labels", [])
            except json.JSONDecodeError:
                extra = []
            for x in extra:
                if x.get("id") in missing and x.get("b") in schema.BUCKETS:
                    x["t"] = re.sub(r"[^a-z0-9\-]+", "-", str(x.get("t", "")).lower()).strip("-")[:40]
                    clean["labels"].append(x)
                    missing.discard(x["id"])
        rep["gap_filled"] = len(info.story_ids) - len(missing) - rep["labels"]

    rep["coverage"] = round(1 - len(missing) / max(len(info.story_ids), 1), 4)
    rep["unlabeled"] = len(missing)
    norm = schema.normalize(clean)
    rec = {
        "window_id": wid,
        "pack": pack,
        "sha256": info.sha256,
        "schema_version": schema.SCHEMA_VERSION,
        "prompt_version": prompt.PROMPT_VERSION,
        "effort": effort,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "calls": calls,
        "validation": rep,
        "bucket_share": bucket_share(clean["labels"], info),
        **norm,
    }
    _write_atomic(out / f"{wid}.json", rec)
    return {
        "wid": wid,
        "s": round(time.monotonic() - t0),
        "in": sum(c["prompt_tokens"] for c in calls),
        "out": sum(c["completion_tokens"] for c in calls),
        "reason": sum(c["reasoning_tokens"] for c in calls),
        "cov": rep["coverage"],
        "ent": len(norm["entities"]),
        "pred": len(norm["predictions"]),
        "retro": len(norm["retrospectives"]),
        "compl": len(norm["complaints"]),
        "bad_ids": rep.get("bad_ids", 0),
    }

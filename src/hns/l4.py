"""L4: AI switching journeys (LONG_CONTEXT §5 L4, AI_PULSE §5-6). Split by person, not by time.

Cohort: commenters with at least one AI Ledger switch tag (considering, completed, reverted, recommending) and at
least 2 AI comments spread over 30+ days. Each context holds the complete Nov 2022 -> Dec 2026 AI history of a
batch of them, in time order, each under a pseudonym `@u_<first 8 hex of HMAC-SHA256(HNS_SALT, by)>`. No usernames.
Savant tracks a per-provider state machine for each person and cites comment ids.

Privacy: shards and per-person outputs stay in data/l4/ (git-ignored). Only aggregates with k >= 20 people per
number are published (site/data/l4.json, reports/l4_journeys.md).
"""

from __future__ import annotations

import json
import random
import re
import statistics as st
from datetime import date, datetime, timezone
from pathlib import Path

import pyarrow as pa

from hns.aipulse import K_MIN, OUT as AP
from hns.config import DATA, ROOT
from hns.dossier import items_glob

OUT = DATA / "l4"
SHARD_EST = 400_000
MAX_AUTHORS = 40
TEXT_MAX = 1500
MIN_COVERAGE = 0.6
STATES = ("none", "using", "trialing", "considering_leaving", "left", "returned", "multi_homing", "locked_in")
PROVIDERS = ("openai", "anthropic", "google", "microsoft", "meta", "mistral", "xai", "deepseek", "qwen", "moonshot",
             "amazon", "local", "other")

INSTRUCTIONS = """The message above holds the complete AI-related Hacker News comment history (Nov 2022 to Dec 2026) of {n} commenters. Each commenter appears under a pseudonymous tag (### @u_xxxxxxxx), with their comments in time order.
Lines: #C <id> | <date> | <story title> | ^ <start of the comment it replies to> | <the commenter's own text>.

Task: for each commenter, track their OWN relationship with each AI provider over time, as a state machine:
none, using, trialing, considering_leaving, left, returned, multi_homing, locked_in.
Count only what the commenter says about their own use (or their own team's), not advice to others or general opinions. Resolve implied references, e.g. "back on ChatGPT after the Claude experiment" or "like I said last year".
Providers: openai, anthropic, google, microsoft, meta, mistral, xai, deepseek, qwen, moonshot, amazon, local (running open models yourself), other.

Go through ALL {n} commenters, in the order they appear. For each one, write their state changes, in time order:
@u_xxxxxxxx | <YYYY-MM-DD> | <provider> | <from state> > <to state> | <evidence comment ids> | <for considering_leaving or left: the provider they are moving toward, else ->
and then exactly one summary line:
SUMMARY | @u_xxxxxxxx | <providers they considered leaving, comma-separated, or none> | <did they act on it: yes, no, partly, unknown, or n/a>
Every commenter gets a SUMMARY line, {n} in total, even one who never states their own use (then no state-change lines, and "none | n/a"). Cite only comment ids from this context. No usernames, no quotes. Plain text only."""


def _body(line: str) -> str:
    """'#C 123 ^45 | 2025-01-02 | text' -> 'text' (first line of a story -> its title)."""
    first = line.split("\n", 1)[0] if line.startswith("#S") else line
    return first.rsplit(" | ", 1)[-1] if line.startswith("#S") else re.sub(r"^#C \d+(?: \^\d+)? \| [\d-]+ \| ?", "", line)


def build(seed: int = 20261213) -> dict:
    from hns.pack import TOKENS_PER_REAL, _con, enc

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "shards").mkdir(exist_ok=True)
    con = _con()
    m, s = f"read_parquet('{AP / 'mentions.parquet'}')", f"read_parquet('{AP / 'switches.parquet'}')"
    rows = con.execute(f"""
        WITH sw AS (SELECT DISTINCT author FROM {s}),
             per AS (SELECT author, count(DISTINCT cid) n, date_diff('day', min(time), max(time)) span FROM {m} GROUP BY 1),
             coh AS (SELECT author FROM per JOIN sw USING (author) WHERE n >= 2 AND span >= 30)
        SELECT DISTINCT mm.cid, mm.author FROM {m} mm JOIN coh USING (author)""").fetchall()
    by_author: dict[str, list[int]] = {}
    for cid, a in rows:
        by_author.setdefault(a, []).append(cid)
    con.register("ids", pa.table({"id": pa.array([c for c, _ in rows], pa.int64())}))
    it = f"read_parquet('{items_glob()}')"
    got = con.execute(f"""
        SELECT c.id, strftime(c.time, '%Y-%m-%d'), c.text, p.text, r.text
        FROM {it} c JOIN ids ON c.id = ids.id
        LEFT JOIN {it} p ON p.id = c.parent
        LEFT JOIN {it} r ON r.id = c.root AND r.kind = 'S'""").fetchall()
    info = {}
    for cid, d, txt, ptxt, rtxt in got:
        body = _body(txt or "")[:TEXT_MAX].replace("\n", " ")
        parent = _body(ptxt or "")[:120].replace("\n", " ") if ptxt and ptxt.startswith("#C") else ""
        title = _body(rtxt or "")[:80] if rtxt else ""
        info[cid] = (d, f"#C {cid} | {d} | {title} | ^ {parent} | {body}")
    E = enc()
    authors = [a for a in by_author if any(c in info for c in by_author[a])]
    random.Random(seed).shuffle(authors)
    shards, cur, n_est = [], [], 0
    blocks = {}
    for a in authors:
        lines = [info[c] for c in by_author[a] if c in info]
        lines.sort()
        tag = "@u_" + a[:8]
        b = f"### {tag} ({len(lines)} comments, {lines[0][0]} to {lines[-1][0]})\n" + "\n".join(x[1] for x in lines)
        t = int(len(E.encode_ordinary(b)) / TOKENS_PER_REAL)
        blocks[a] = (tag, b, t)
        if cur and (n_est + t > SHARD_EST or len(cur) >= MAX_AUTHORS):
            shards.append(cur)
            cur, n_est = [], 0
        cur.append(a)
        n_est += t
    if cur:
        shards.append(cur)
    meta = []
    for k, sh in enumerate(shards):
        text = "\n\n".join(blocks[a][1] for a in sh)
        (OUT / "shards" / f"s{k:02d}.txt").write_text(text)
        meta.append({"shard": k, "authors": len(sh), "est_tokens": sum(blocks[a][2] for a in sh),
                     "tags": [blocks[a][0] for a in sh]})
    (OUT / "shards" / "index.json").write_text(json.dumps(meta))
    return {"authors": len(authors), "comments": len(info), "shards": len(shards),
            "est_tokens": sum(x["est_tokens"] for x in meta), "max_shard": max(x["est_tokens"] for x in meta)}


_LINE = re.compile(r"^(@u_[0-9a-f]{8})\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*([a-z_]+)\s*\|\s*([a-z_]+)\s*>\s*([a-z_]+)\s*\|\s*([^|]*)\|\s*(.*)$")
_SUM = re.compile(r"^SUMMARY\s*\|\s*(@u_[0-9a-f]{8})\s*\|\s*([^|]*)\|\s*(.*)$")


def parse(text: str, tags: set[str], ids: set[int]) -> tuple[list[dict], list[dict], dict]:
    trans, sums, rep = [], [], {"lines": 0, "bad_tag": 0, "bad_state": 0, "bad_ids": 0}
    for line in (text or "").splitlines():
        line = line.strip().lstrip("-* ").strip()
        if m := _LINE.match(line):
            rep["lines"] += 1
            tag, d, p, a, b, ev, tgt = m.groups()
            if tag not in tags:
                rep["bad_tag"] += 1
                continue
            if a not in STATES or b not in STATES or p not in PROVIDERS:
                rep["bad_state"] += 1
                continue
            got = [int(x) for x in re.findall(r"\d{5,}", ev)]
            rep["bad_ids"] += sum(x not in ids for x in got)
            tgt = tgt.strip().strip(".").lower()
            trans.append({"tag": tag, "date": d, "p": p, "from": a, "to": b, "ev": [x for x in got if x in ids],
                          "target": tgt if tgt in PROVIDERS else None})
        elif m := _SUM.match(line):
            tag, cons, acted = m.groups()
            if tag in tags:
                sums.append({"tag": tag, "considered": [x.strip() for x in cons.split(",") if x.strip() in PROVIDERS],
                             "acted": acted.strip().lower().split()[0] if acted.strip() else "unknown"})
    return trans, sums, rep


async def run_shard(http, lim, k: int, effort: str = "high") -> dict:
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic
    from hns.prompts.p1 import WINDOW_SYSTEM

    f = OUT / "out" / f"s{k:02d}.json"
    if f.exists():
        return json.loads(f.read_text())
    meta = json.loads((OUT / "shards" / "index.json").read_text())[k]
    text = (OUT / "shards" / f"s{k:02d}.txt").read_text()
    ids = {int(x) for x in re.findall(r"^#C (\d+)", text, re.M)}
    msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text},
            {"role": "user", "content": INSTRUCTIONS.format(n=meta["authors"])}]
    await lim.acquire(meta["est_tokens"])
    try:
        r = await chat(http, msgs, max_tokens=150_000, reasoning_effort=effort, cache_key=f"l4:s{k:02d}",
                       est_prompt_tokens=meta["est_tokens"], meta={"pass": "l4", "window": f"l4:s{k:02d}", "label": None})
    finally:
        await lim.release(meta["est_tokens"])
    trans, sums, rep = parse(r.content or "", set(meta["tags"]), ids)
    rep["coverage"] = round(len({x["tag"] for x in sums}) / meta["authors"], 3)
    if rep["coverage"] < MIN_COVERAGE:
        # Seen Dec 13: a batch answered "I can't do this one" after 83 reasoning tokens. Keep it aside and fail, so the
        # next `hns l4 run` retries the batch instead of counting an empty journey set.
        bad = OUT / "_suspect" / f"s{k:02d}.{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json"
        bad.parent.mkdir(parents=True, exist_ok=True)
        bad.write_text(json.dumps({"shard": k, "usage": _usage(r), "parse": rep, "raw": r.content}))
        raise RuntimeError(f"low coverage {rep['coverage']:.0%} ({len(sums)} of {meta['authors']} people)")
    obj = {"shard": k, "effort": effort, "usage": _usage(r), "parse": rep, "transitions": trans, "summaries": sums,
           "raw": r.content, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    f.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(f, obj)
    return obj


def aggregate() -> dict:
    """Intent -> action from the journeys. Aggregates only; every published number has >= K_MIN people."""
    outs = [json.loads(f.read_text()) for f in sorted((OUT / "out").glob("s*.json"))]
    trans = [t for o in outs for t in o["transitions"]]
    sums = [x for o in outs for x in o["summaries"]]
    by = {}
    for t in trans:
        by.setdefault((t["tag"], t["p"]), []).append(t)
    day = lambda s: date.fromisoformat(s)
    cohorts = []   # one row per (person, provider) where they considered leaving
    for (tag, p), ts in by.items():
        ts.sort(key=lambda t: t["date"])
        first = next((t for t in ts if t["to"] == "considering_leaving"), None)
        if not first:
            continue
        t0 = day(first["date"])
        left = next((t for t in ts if t["to"] == "left" and day(t["date"]) >= t0), None)
        back = left and next((t for t in ts if t["to"] == "returned" and day(t["date"]) > day(left["date"])), None)
        cohorts.append({"p": p, "t0": t0, "left": left is not None, "days": (day(left["date"]) - t0).days if left else None,
                        "within180": bool(left) and (day(left["date"]) - t0).days <= 180, "returned": bool(back),
                        "year": t0.year})
    left_any = {(t["tag"], t["p"]) for t in trans if t["to"] == "left"}
    sup = lambda v: v if v >= K_MIN else None

    def summarize(rows):
        n = len(rows)
        lf = [r for r in rows if r["left"]]
        return {"considered": n, "left": sup(len(lf)), "left_share": round(len(lf) / n, 3) if len(lf) >= K_MIN else None,
                "left_within_180d": sup(sum(r["within180"] for r in rows)),
                "median_days_to_leave": round(st.median([r["days"] for r in lf])) if len(lf) >= K_MIN else None,
                "returned_after_leaving": sup(sum(r["returned"] for r in lf)),
                "return_share": round(sum(r["returned"] for r in lf) / len(lf), 3) if len(lf) >= K_MIN and sum(r["returned"] for r in lf) >= K_MIN else None}

    overall = summarize(cohorts) if len(cohorts) >= K_MIN else None
    per_provider = {p: summarize(rs) for p in PROVIDERS if len(rs := [r for r in cohorts if r["p"] == p]) >= K_MIN}
    per_year = {y: summarize(rs) for y in sorted({r["year"] for r in cohorts}) if len(rs := [r for r in cohorts if r["year"] == y]) >= K_MIN}
    flows = {}
    for t in trans:
        if t["to"] == "left" and t["target"]:
            flows[(t["p"], t["target"])] = flows.get((t["p"], t["target"]), set()) | {t["tag"]}
    flows = [{"src": a, "dst": b, "people": len(v)} for (a, b), v in sorted(flows.items(), key=lambda kv: -len(kv[1])) if len(v) >= K_MIN]
    reps = [o["parse"] for o in outs]
    data = {"built": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "k_min": K_MIN,
            "shards": len(outs), "people_with_journeys": len({t["tag"] for t in trans}),
            "transitions": len(trans), "overall": overall, "per_provider": per_provider, "per_year": per_year,
            "left_flows": flows, "left_any_people": len({tag for tag, _ in left_any}),
            "parse": {k: sum(r.get(k, 0) for r in reps) for k in ("lines", "bad_tag", "bad_state", "bad_ids")}}
    (ROOT / "site" / "data" / "l4.json").write_text(json.dumps(data, default=str))
    _report(data, outs)
    return data


def _report(d: dict, outs: list[dict]) -> None:
    from hns.aipulse import NAMES

    cov = [o["parse"].get("coverage", 0) for o in outs]
    pct = lambda v: "–" if v is None else f"{100 * v:.0f}%"
    num = lambda v: "–" if v is None else f"{v:,}"
    o = d["overall"] or {}
    L = ["# L4: AI switching journeys — talk vs. walk", "",
         f"Generated {d['built']} by `hns l4 report` (no model call).", "",
         f"**What ran.** {d['people_with_journeys']:,} of the 2,289 commenters with a switch-related AI Ledger tag got a per-person journey. "
         "Each person's whole Nov 2022 → Dec 2026 AI history is in one context, under a pseudonym (`@u_` plus 8 hex of a salted hash), in batches of at most 40 people. "
         "Savant tracked a state machine per provider (using, trialing, considering leaving, left, returned, multi-homing, locked in), citing comment ids. "
         f"Mean coverage was {pct(sum(cov) / len(cov))} of the people in each batch (lowest {pct(min(cov))}). "
         f"Per-person journeys stay in `data/l4/`, and only totals with at least {d['k_min']} people are published.", "",
         "## Talk vs. walk", "",
         "| | People |", "|---|---:|",
         f"| Considered leaving a provider (person–provider pairs) | {num(o.get('considered'))} |",
         f"| …and later said they left it | {num(o.get('left'))} ({pct(o.get('left_share'))}) |",
         f"| …left within 180 days | {num(o.get('left_within_180d'))} |",
         f"| …and later came back | {num(o.get('returned_after_leaving'))} |", "",
         f"Median time from first considering it to leaving: **{o.get('median_days_to_leave', '–')} days**.", "",
         "## By the provider they considered leaving", "",
         "| Provider | Considered leaving | Left | Median days |", "|---|---:|---:|---:|"]
    for p, v in sorted(d["per_provider"].items(), key=lambda kv: -kv[1]["considered"]):
        L.append(f"| {NAMES.get(p, p)} | {v['considered']} | {pct(v['left_share'])} | {v['median_days_to_leave'] or '–'} |")
    L += ["", "## By the year they first considered it", "", "| Year | Considered leaving | Left |", "|---|---:|---:|"]
    for y, v in d["per_year"].items():
        L.append(f"| {y} | {v['considered']} | {pct(v['left_share'])} |")
    if d["left_flows"]:
        L += ["", "## Where leavers went", "", "| From | To | People |", "|---|---|---:|"]
        L += [f"| {NAMES.get(f['src'], f['src'])} | {NAMES.get(f['dst'], f['dst'])} | {f['people']} |" for f in d["left_flows"]]
    L += ["", "## Caveats", "",
          "- The cohort was selected through AI Ledger switch tags, so it over-represents people who talk about switching. These rates describe that group, not HN commenters in general.",
          "- \"Left\" means the person said so in a later comment. People who left and stopped posting about it count as not having left.",
          "- This is per-person tracking. Each batch is ~300K tokens, beyond a 128K model's window, but a pipeline could process one person at a time, so we don't count L4 as evidence that long context is necessary.",
          f"- Parse: {d['parse']['lines']:,} state-change lines; {d['parse']['bad_state']} used a state or provider outside the vocabulary and were dropped; {d['parse']['bad_ids']} cited ids not in the context."]
    (ROOT / "reports" / "l4_journeys.md").write_text("\n".join(L) + "\n")

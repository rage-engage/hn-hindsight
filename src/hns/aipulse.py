"""AI Pulse aggregates (AI_PULSE §5-6) from AI Ledger v2 records. No model call.

- Records come from runs/ai/<pack>/w*.json for the five production packs (2022-11 -> 2026-12), all at effort low.
- Each record is joined to its comment's time and author in DuckDB AFTER extraction. Authors are hashed with
  HMAC-SHA256(HNS_SALT, by) and raw handles are dropped right away. The per-mention table with hashes stays in
  data/aipulse/ (git-ignored).
- Everything published (site/data/aipulse.json, reports/ai_pulse.md) is an aggregate. Any cell that counts people,
  or whose mean is taken over people, is suppressed when it has fewer than K_MIN = 20 distinct authors.
- Politics is count-only: records tagged `politics` keep their mention but carry no sentiment, aspects or switches
  (enforced in the parser), and they're excluded from sentiment and praise here.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import os
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa

from hns.config import DATA, ROOT, RUNS, load_env
from hns.pack import _con, _src, source_files

OUT = DATA / "aipulse"
PACKS = ("ai-sel-pilot", "ai-sel-2023b", "ai-sel-2024", "ai-sel-2025a", "ai-sel-2026b")
K_MIN = 20
PRIOR_N = 20          # Bayesian smoothing of net sentiment toward the provider's all-time mean
SITE_JSON = ROOT / "site" / "data" / "aipulse.json"
REPORT = ROOT / "reports" / "ai_pulse.md"
NAMES = {"openai": "OpenAI", "anthropic": "Anthropic", "google": "Google", "meta": "Meta", "mistral": "Mistral",
         "xai": "xAI", "deepseek": "DeepSeek", "qwen": "Qwen (Alibaba)", "microsoft": "Microsoft", "amazon": "Amazon",
         "cohere": "Cohere", "moonshot": "Moonshot", "subq": "Subquadratic", "local": "Local / open weights",
         "other": "Other"}


def _salt() -> bytes:
    load_env()
    s = os.environ.get("HNS_SALT")
    if not s:
        raise RuntimeError("HNS_SALT is not set (expected in .env)")
    return s.encode()


def author_hash(by: str, salt: bytes) -> str:
    return hmac.new(salt, by.encode(), hashlib.sha256).hexdigest()


def load_records() -> tuple[pa.Table, pa.Table, pa.Table]:
    """(mentions, switches, aspects), one row each, deduplicated by comment id across windows."""
    seen: set[int] = set()
    M = {k: [] for k in ("cid", "p", "mod", "rel", "sent", "lock", "politics", "pack")}
    S = {k: [] for k in ("cid", "src", "dst", "st")}
    A = {k: [] for k in ("cid", "p", "aspect", "pol")}
    for pack in PACKS:
        for f in sorted((RUNS / "ai" / pack).glob("w*.json")):
            for r in json.loads(f.read_text())["records"]:
                cid = r["cid"]
                if cid in seen:
                    continue
                seen.add(cid)
                pol = any(a["a"] == "politics" for a in r["asp"])
                for m in r["m"]:
                    M["cid"].append(cid); M["p"].append(m["p"]); M["mod"].append(m["mod"]); M["rel"].append(m["rel"])
                    M["sent"].append(m["sent"]); M["lock"].append(r["lock"]); M["politics"].append(pol); M["pack"].append(pack)
                for s in r["sw"]:
                    S["cid"].append(cid); S["src"].append(s["from"]); S["dst"].append(s["to"]); S["st"].append(s["st"])
                if pol:
                    continue
                # v2 aspects are per comment. Attribute each to the providers whose sentiment has the same sign
                # (a complaint goes to the provider the writer is negative about); if none match, to all of them.
                for a in r["asp"]:
                    sign = 1 if a["pol"] == "+" else -1
                    ps = [m["p"] for m in r["m"] if m["sent"] * sign > 0] or [m["p"] for m in r["m"]]
                    for p in dict.fromkeys(ps):
                        A["cid"].append(cid); A["p"].append(p); A["aspect"].append(a["a"]); A["pol"].append(a["pol"])
    return pa.table(M), pa.table(S), pa.table(A)


def _join_authors(con, cids: list[int]) -> None:
    """Register table `cm(cid, time, author)`; raw handles are hashed and discarded inside this function."""
    con.register("cids", pa.table({"id": pa.array(sorted(cids), pa.uint32())}))
    rows = con.execute(f'SELECT s.id, s.time, s."by" FROM {_src(source_files("2022-11"))} s JOIN cids USING (id)').fetchall()
    salt = _salt()
    cm = pa.table({"cid": [r[0] for r in rows], "time": [r[1] for r in rows],
                   "author": [author_hash(r[2], salt) if r[2] else None for r in rows]})
    del rows
    con.register("cm", cm)


def build() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    M, S, A = load_records()
    con = _con()
    con.register("m0", M); con.register("s0", S); con.register("a0", A)
    _join_authors(con, M.column("cid").to_pylist())
    for name, src in (("mentions", "m0"), ("switches", "s0"), ("aspects", "a0")):
        con.execute(f"""COPY (SELECT x.*, cm.time, cm.author, date_trunc('week', cm.time) AS week,
                                     strftime(cm.time, '%Y-%m') AS month,
                                     strftime(cm.time, '%Y') || '-Q' || CAST(quarter(cm.time) AS VARCHAR) AS qtr
                              FROM {src} x JOIN cm USING (cid) WHERE cm.author IS NOT NULL)
                        TO '{OUT / f"{name}.parquet"}' (FORMAT parquet)""")
    m, s, a = (f"read_parquet('{OUT / f'{n}.parquet'}')" for n in ("mentions", "switches", "aspects"))
    k = K_MIN
    def q(sql: str) -> list[dict]:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    # Per provider per period: people counts and sentiment. Suppression happens in Python below.
    def series(period: str) -> list[dict]:
        return q(f"""
            WITH base AS (SELECT {period} AS t, p, author, rel, sent, lock, politics FROM {m}),
                 prior AS (SELECT p, avg(sent / 2.0) AS mu FROM {m} WHERE NOT politics GROUP BY 1)
            SELECT t, p, count(*) AS mentions,
                   count(DISTINCT author) AS authors,
                   count(DISTINCT author) FILTER (WHERE rel = 'current') AS users,
                   count(DISTINCT author) FILTER (WHERE rel = 'current' AND sent <= -1 AND NOT politics) AS unhappy,
                   count(DISTINCT author) FILTER (WHERE rel = 'current' AND sent <= -1 AND lock IS NOT NULL) AS stuck,
                   count(DISTINCT author) FILTER (WHERE NOT politics) AS sent_authors,
                   (sum(sent / 2.0) FILTER (WHERE NOT politics) + {PRIOR_N} * any_value(prior.mu))
                     / (count(*) FILTER (WHERE NOT politics) + {PRIOR_N}) AS net_sent,
                   stddev_samp(sent / 2.0) FILTER (WHERE NOT politics) AS sd,
                   count(*) FILTER (WHERE NOT politics) AS n_sent,
                   avg(CASE WHEN sent >= 1 THEN 1.0 ELSE 0.0 END) FILTER (WHERE NOT politics) AS praise
            FROM base JOIN prior USING (p) GROUP BY 1, 2 ORDER BY 1, 2""")

    def publish(rows: list[dict]) -> list[dict]:
        out = []
        for r in rows:
            sup = lambda v: v if v is not None and v >= k else None
            ok_sent = r["sent_authors"] >= k
            half = 1.645 * (r["sd"] or 0) / max(1, r["n_sent"]) ** 0.5
            t = r["t"].strftime("%Y-%m-%d") if hasattr(r["t"], "strftime") else r["t"]
            out.append({"t": t, "p": r["p"], "mentions": r["mentions"], "authors": sup(r["authors"]),
                        "users": sup(r["users"]), "unhappy": sup(r["unhappy"]), "stuck": sup(r["stuck"]),
                        "net": round(r["net_sent"], 3) if ok_sent else None,
                        "lo": round(r["net_sent"] - half, 3) if ok_sent else None,
                        "hi": round(r["net_sent"] + half, 3) if ok_sent else None,
                        "praise": round(r["praise"], 3) if ok_sent and r["praise"] is not None else None})
        return out

    monthly, weekly, quarterly = publish(series("month")), publish(series("week")), publish(series("qtr"))

    # Usage share among self-reported current users, per month (only providers whose cell passed k).
    share = {}
    for r in monthly:
        if r["users"]:
            share.setdefault(r["t"], {})[r["p"]] = r["users"]
    shares = [{"t": t, "p": p, "share": round(v / sum(d.values()), 4)} for t, d in sorted(share.items()) for p, v in d.items()]

    # Multi-homing: authors reporting >= 2 providers as current within the same month.
    multi = q(f"""WITH c AS (SELECT month, author, count(DISTINCT p) AS n FROM {m} WHERE rel = 'current' GROUP BY 1, 2)
                  SELECT month AS t, count(*) AS users, count(*) FILTER (WHERE n >= 2) AS multi FROM c GROUP BY 1 ORDER BY 1""")
    multi = [{"t": r["t"], "users": r["users"], "multi": r["multi"] if r["multi"] >= k else None,
              "rate": round(r["multi"] / r["users"], 3) if r["multi"] >= k else None} for r in multi]

    # Switch flows per quarter and status, counted in distinct authors.
    flows = [r for r in q(f"""SELECT qtr AS t, src, dst, st, count(DISTINCT author) AS authors FROM {s}
                               WHERE src <> dst GROUP BY 1, 2, 3, 4 ORDER BY 1""") if r["authors"] >= k]
    flows_all = [r for r in q(f"""SELECT strftime(time, '%Y') AS t, src, dst, st, count(DISTINCT author) AS authors FROM {s}
                                   WHERE src <> dst GROUP BY 1, 2, 3, 4 ORDER BY 1""") if r["authors"] >= k]

    # Churn intent: distinct authors considering leaving X, against X's current users, per quarter.
    churn = q(f"""SELECT x.qtr AS t, x.src AS p, count(DISTINCT x.author) AS considering
                  FROM {s} x WHERE x.st = 'considering' GROUP BY 1, 2""")
    users_q = {(r["t"], r["p"]): r["users"] for r in quarterly}
    churn = [{"t": r["t"], "p": r["p"], "considering": r["considering"],
              "index": round(r["considering"] / users_q[(r["t"], r["p"])], 3)}
             for r in churn if r["considering"] >= k and users_q.get((r["t"], r["p"]))]

    # Lock-in reasons among unhappy current users ("stuck"), per provider and year.
    lock = [r for r in q(f"""SELECT strftime(time, '%Y') AS t, p, lock, count(DISTINCT author) AS authors FROM {m}
                              WHERE rel = 'current' AND lock IS NOT NULL GROUP BY 1, 2, 3 ORDER BY 1""") if r["authors"] >= k]

    # Reasons: aspect x provider x year, in distinct authors, split by polarity.
    reasons = [r for r in q(f"""SELECT strftime(time, '%Y') AS t, p, aspect, pol, count(DISTINCT author) AS authors FROM {a}
                                 GROUP BY 1, 2, 3, 4 ORDER BY 1""") if r["authors"] >= k]

    # Intent -> action (deterministic join; AI_PULSE §6 baseline, since L4 journeys weren't run).
    # Cohort: an author's FIRST 'considering' switch away from X. Outcome within 180 days: they report a completed
    # switch away from X, or say they're a former user of X, or report the target as current.
    conv = q(f"""
        WITH first_c AS (SELECT author, src, arg_min(dst, time) AS dst, min(time) AS t0 FROM {s}
                         WHERE st = 'considering' GROUP BY 1, 2),
             later AS (
               SELECT f.author, f.src, f.t0, strftime(f.t0, '%Y') || CASE WHEN month(f.t0) <= 6 THEN '-H1' ELSE '-H2' END AS h,
                 bool_or(x.st = 'completed' AND x.src = f.src AND x.time > f.t0 AND x.time <= f.t0 + INTERVAL 180 DAY) AS done_sw,
                 bool_or(x.st = 'reverted' AND x.dst = f.src AND x.time > f.t0 AND x.time <= f.t0 + INTERVAL 180 DAY) AS reverted
               FROM first_c f LEFT JOIN {s} x ON x.author = f.author GROUP BY 1, 2, 3),
             rel AS (
               SELECT f.author, f.src,
                 bool_or(mm.p = f.src AND mm.rel = 'former' AND mm.time > f.t0 AND mm.time <= f.t0 + INTERVAL 180 DAY) AS former,
                 bool_or(mm.p = f.dst AND mm.rel = 'current' AND mm.time > f.t0 AND mm.time <= f.t0 + INTERVAL 180 DAY) AS on_target,
                 bool_or(mm.p = f.src AND mm.rel = 'current' AND mm.time > f.t0 + INTERVAL 30 DAY AND mm.time <= f.t0 + INTERVAL 180 DAY) AS still_on,
                 bool_or(mm.time > f.t0 AND mm.time <= f.t0 + INTERVAL 180 DAY) AS seen_again
               FROM first_c f LEFT JOIN {m} mm ON mm.author = f.author GROUP BY 1, 2)
        SELECT l.h AS t, l.src AS p, count(*) AS cohort,
               count(*) FILTER (WHERE r.seen_again) AS seen_again,
               count(*) FILTER (WHERE l.done_sw OR r.former OR r.on_target) AS acted,
               count(*) FILTER (WHERE r.still_on AND NOT (l.done_sw OR r.former OR r.on_target)) AS stayed
        FROM later l JOIN rel r USING (author, src) GROUP BY 1, 2 ORDER BY 1, 2""")
    sup = lambda v: v if v is not None and v >= k else None
    conv = [{"t": r["t"], "p": r["p"], "cohort": r["cohort"], "seen_again": sup(r["seen_again"]), "acted": sup(r["acted"]),
             "stayed": sup(r["stayed"]),
             "rate": round(r["acted"] / r["seen_again"], 3) if r["seen_again"] >= k and r["acted"] >= k else None}
            for r in conv if r["cohort"] >= k]
    conv_all = q(f"""
        WITH first_c AS (SELECT author, src, arg_min(dst, time) AS dst, min(time) AS t0 FROM {s} WHERE st = 'considering' GROUP BY 1, 2)
        SELECT count(*) AS cohort,
          count(*) FILTER (WHERE EXISTS (SELECT 1 FROM {m} mm WHERE mm.author = f.author AND mm.time > f.t0 AND mm.time <= f.t0 + INTERVAL 180 DAY)) AS seen_again,
          count(*) FILTER (WHERE EXISTS (SELECT 1 FROM {s} x WHERE x.author = f.author AND x.st = 'completed' AND x.src = f.src AND x.time > f.t0 AND x.time <= f.t0 + INTERVAL 180 DAY)
                              OR EXISTS (SELECT 1 FROM {m} mm WHERE mm.author = f.author AND mm.time > f.t0 AND mm.time <= f.t0 + INTERVAL 180 DAY
                                         AND ((mm.p = f.src AND mm.rel = 'former') OR (mm.p = f.dst AND mm.rel = 'current')))) AS acted
        FROM first_c f""")[0]
    conv_all = {kk: sup(v) for kk, v in conv_all.items()}

    tot = q(f"""SELECT count(*) AS mentions, count(DISTINCT cid) AS comments, count(DISTINCT author) AS authors,
                       count(*) FILTER (WHERE politics) AS politics, min(month) AS first, max(month) AS last FROM {m}""")[0]
    sw_tot = [r for r in q(f"SELECT st, count(*) AS n, count(DISTINCT author) AS authors FROM {s} GROUP BY 1 ORDER BY 2 DESC")
              if r["authors"] >= k]
    top = [r["p"] for r in q(f"""SELECT p, count(DISTINCT author) FILTER (WHERE rel = 'current') AS u FROM {m}
                                  GROUP BY 1 ORDER BY 2 DESC""") if r["u"] >= k]
    data = {"built": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "k_min": k, "names": NAMES, "providers": top,
            "totals": tot, "switch_totals": sw_tot, "monthly": monthly, "weekly": weekly, "quarterly": quarterly,
            "shares": shares, "multi": multi, "flows": flows, "flows_by_year": flows_all, "churn": churn, "lock": lock,
            "reasons": reasons, "conversion": conv, "conversion_all": conv_all}
    SITE_JSON.parent.mkdir(parents=True, exist_ok=True)
    SITE_JSON.write_text(json.dumps(data, separators=(",", ":"), default=str))
    return data


# ---------------------------------------------------------------- launch markers (AI_PULSE §6)

LAUNCH_INSTRUCTIONS = """Above is every Hacker News story from Nov 2022 to Dec 2026 with at least 100 points whose title names an AI assistant, model, provider or AI coding tool, in time order. Lines: #S <id> | <date> | pts <points> | <title>.

Task: list the launches and events that mattered most to people choosing an AI assistant: major model releases, product launches, pricing or plan-limit changes, big outages, and policy changes that affected users. At most 60, the most consequential first within each year.
Write one line per event, in time order:
EVENT | <YYYY-MM-DD> | <provider: openai|anthropic|google|microsoft|meta|mistral|xai|deepseek|qwen|moonshot|amazon|local|other> | <kind: model|product|pricing|outage|policy> | <story id> | <at most 10 words naming the event>
Use only story ids from the list above, and the story's date. Leave out anything about politics or government. No usernames. Plain text only."""


async def launches(http) -> list[dict]:
    from hns.client import chat
    from hns.guards import is_political
    from hns.prompts.p1 import WINDOW_SYSTEM

    text = (OUT / "launch_titles.txt").read_text()
    ids = {int(x) for x in re.findall(r"^#S (\d+)", text, re.M)}
    msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text},
            {"role": "user", "content": LAUNCH_INSTRUCTIONS}]
    r = await chat(http, msgs, max_tokens=60_000, reasoning_effort="high", cache_key="aipulse:launches",
                   est_prompt_tokens=len(text) // 4, meta={"pass": "aipulse", "window": "launches", "label": None})
    out = []
    for line in (r.content or "").splitlines():
        parts = [p.strip() for p in line.strip().split("|")]
        if len(parts) >= 6 and parts[0] == "EVENT" and parts[4].isdigit() and int(parts[4]) in ids and not is_political(parts[5]):
            out.append({"date": parts[1], "p": parts[2], "kind": parts[3], "id": int(parts[4]), "what": parts[5]})
    (OUT / "launches_raw.txt").write_text(r.content or "")
    (ROOT / "site" / "data" / "launches.json").write_text(json.dumps(out))
    return out


# ---------------------------------------------------------------- precision check of "current user" tags

VERIFY_PROVIDERS = ("openai", "anthropic", "google", "microsoft", "local", "deepseek")
VERIFY_INSTRUCTIONS = """Above are {n} Hacker News comments. Each block starts with "### <item number> | provider: <name>", then the story title, the start of the comment it replies to (after ^), and the comment itself.

For each item, answer one question: does the WRITER say or clearly imply that they (or their own team) currently use the named provider's AI models or products? Opinions about the provider, advice to others, news, explanations, investing talk and quoting someone else all count as no. Using a product built on the provider's model counts as yes only if the comment says so.
Write exactly one line per item, in order:
<item number> | <yes|no|unclear> | <at most 12 words why>
No usernames. Plain text only."""


async def verify_current(http, per_provider: int = 100, seed: int = 20261213) -> dict:
    """Savant re-judges a stratified sample of 'current user' tags, one comment at a time (no author, no usernames).
    Per-item results stay in data/aipulse/verify.json; only per-provider rates are published."""
    import asyncio
    import random

    from hns.client import chat
    from hns.dossier import items_glob
    from hns.l4 import _body
    from hns.prompts.p1 import WINDOW_SYSTEM

    con = _con()
    m = f"read_parquet('{OUT / 'mentions.parquet'}')"
    rnd = random.Random(seed)
    items: list[tuple[str, int]] = []
    for p in VERIFY_PROVIDERS:
        ids = sorted(r[0] for r in con.execute(f"SELECT DISTINCT cid FROM {m} WHERE p = '{p}' AND rel = 'current' AND NOT politics").fetchall())
        items += [(p, c) for c in rnd.sample(ids, min(per_provider, len(ids)))]
    hand = {(i["kind"].split(":")[1], i["cid"]): i["verdict"] for i in json.loads((OUT / "audit.json").read_text())["items"]
            if i["kind"].startswith("current:")}
    items += [k for k in hand if k not in set(items)]
    con.register("vids", pa.table({"id": pa.array(sorted({c for _, c in items}), pa.int64())}))
    it = f"read_parquet('{items_glob()}')"
    txt = {cid: (_body(t or "")[:2000].replace("\n", " "), _body(pt or "")[:200].replace("\n", " ") if pt and pt.startswith("#C") else "",
                 _body(rt or "")[:100] if rt else "")
           for cid, t, pt, rt in con.execute(f"""SELECT c.id, c.text, pp.text, r.text FROM {it} c JOIN vids ON c.id = vids.id
                                                 LEFT JOIN {it} pp ON pp.id = c.parent LEFT JOIN {it} r ON r.id = c.root AND r.kind = 'S'""").fetchall()}
    items = [x for x in items if x[1] in txt]
    batches = [items[i:i + 100] for i in range(0, len(items), 100)]

    async def one(b: list[tuple[str, int]]):
        blocks = [f"### {k + 1} | provider: {NAMES[p]}\n{txt[c][2]}\n^ {txt[c][1]}\n{txt[c][0]}" for k, (p, c) in enumerate(b)]
        msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": "\n\n".join(blocks)},
                {"role": "user", "content": VERIFY_INSTRUCTIONS.format(n=len(b))}]
        r = await chat(http, msgs, max_tokens=40_000, reasoning_effort="high", cache_key=f"aipulse:verify:{b[0][1]}",
                       est_prompt_tokens=sum(len(x) for x in blocks) // 4, meta={"pass": "aipulse", "window": "verify", "label": None})
        out = {}
        for line in (r.content or "").splitlines():
            parts = [x.strip() for x in line.split("|")]
            if len(parts) >= 3 and parts[0].isdigit() and parts[1] in ("yes", "no", "unclear") and 1 <= int(parts[0]) <= len(b):
                out[int(parts[0]) - 1] = (parts[1], parts[2])
        return [{"p": p, "cid": c, "verdict": out.get(k, ("missing", ""))[0], "why": out.get(k, ("", ""))[1],
                 "hand": hand.get((p, c))} for k, (p, c) in enumerate(b)]

    rows = [x for res in await asyncio.gather(*(one(b) for b in batches)) for x in res]
    (OUT / "verify.json").write_text(json.dumps(rows, indent=1))

    def wilson(k: int, n: int) -> tuple[float, float]:
        if not n:
            return (0.0, 0.0)
        z, ph = 1.96, k / n
        c = (ph + z * z / (2 * n)) / (1 + z * z / n)
        h = z * ((ph * (1 - ph) + z * z / (4 * n)) / n) ** 0.5 / (1 + z * z / n)
        return (round(c - h, 3), round(c + h, 3))

    sample = {(p, c) for p, c in items if (p, c) not in hand or True}
    per = {}
    for p in VERIFY_PROVIDERS:
        rs = [r for r in rows if r["p"] == p and r["hand"] is None or (r["p"] == p and r["hand"] is not None and False)]
        rs = [r for r in rows if r["p"] == p][:per_provider]
        y, n_ = sum(r["verdict"] == "yes" for r in rs), sum(r["verdict"] == "no" for r in rs)
        per[p] = {"checked": len(rs), "yes": y, "no": n_, "unclear": sum(r["verdict"] == "unclear" for r in rs),
                  "missing": sum(r["verdict"] == "missing" for r in rs),
                  "precision": round(y / (y + n_), 3) if y + n_ else None, "ci95": wilson(y, y + n_)}
    hv = [r for r in rows if r["hand"] in ("ok", "wrong") and r["verdict"] in ("yes", "no")]
    agree = sum((r["hand"] == "ok") == (r["verdict"] == "yes") for r in hv)
    res = {"per_provider": per, "hand_agreement": {"compared": len(hv), "agree": agree}}
    (OUT / "verify_summary.json").write_text(json.dumps(res))  # not published: agreement with hand labels was 15/26
    return res

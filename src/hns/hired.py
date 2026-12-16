"""How many HN commenters say they got hired through HN?

Deterministic candidates (comments that put hiring words next to HN words, plus every comment in the "who's been
hired through HN?" Ask HN threads and the replies to that question asked in comments), tagged by Savant one comment
at a time, counted per year. Tagging is local, so the candidates go in a few time-ordered windows.

    uv run hns hired build      # candidates + deterministic tables, no model call
    uv run hns hired run        # one Savant call per window (resumable)
    uv run hns hired publish    # counts per year, channels, verbatim quote check -> runs/hired/summary.json
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from datetime import datetime, timezone

import pyarrow as pa

from hns.config import DATA, RUNS

OUT = RUNS / "hired"
DOSSIER = DATA / "hired"
SINCE = "2007-01-01"
WINDOW = 700  # candidates per tagging call
LONG = 1500  # longer comments keep their start and the hit, cut deterministically

HN = (r"(\bhn\b|hacker ?news|who.?s ?hiring|who is hiring|whoishiring|hiring thread|wants to be hired"
      r"|\bycombinator\.com/item|these threads|this thread)")
HIRE = (r"(hired|hire me|hiring me|my (current |first |last |previous |new |present )?(job|position|role|gig|employer|internship|contract|team)"
        r"|got (a|the|my|an|me a|me my) (job|offer|position|role|gig|interview|internship|contract)|landed|job offer|offered me"
        r"|found (a|my|our) (job|position|role|employer|hires?)|got (an? )?(offer|interview)|recruited|ended up (working|joining)"
        r"|joined (them|the company|as)|work(ing)? (at|for) (them|my current)|applied)")
GAP = r"[^.!?\n]{0,80}"
CLAIM = f"({HIRE}{GAP}{HN}|{HN}{GAP}{HIRE})"
ASK = (r"(been hired|get hired|got hired|gotten hired|get a job|got a job|gotten a job|found a job|land(ed)? a job|get jobs|got jobs"
       r"|success stor|hired anyone|hired someone|made a hire|any hires)")
STRICT_HN = r"(who.?s ?hiring|who is hiring|whoishiring|wants to be hired|hiring thread|these threads|(through|via|from|on) (hn|hacker ?news))"
ASK_COMMENT = f"({ASK}{GAP}{STRICT_HN}|{STRICT_HN}{GAP}{ASK})"
# Ask HN / Tell HN threads whose question is "did you get hired (or hire) through HN?" or "what has HN given you?":
# all their comments are candidates, since a reply there need not say "HN". Picked by hand from title searches
# ("Offer HN", Show HN success stories and job-board Show HNs left out), so the list is fixed and reproducible.
ASK_THREADS = [1262033, 2952066, 3401885, 4585953, 6097386, 7387512, 8126217, 8806888, 9888553, 12854463, 15340323,
               19062296, 20330818, 21132292, 21705735, 23048220, 24518773, 28719910, 30522436, 31240297, 33085913,
               35781605, 36168182, 38103362, 38851097, 40849492, 40932948, 42428507, 42584093, 44160465, 45224171,
               45570201, 48033457, 48762357,
               # added after the first run showed hire claims clustered in them
               36160198, 5808063, 18247323, 10822086, 22468924, 23749660, 19811805, 36573897, 43782146, 25431413,
               7832404, 42980528, 45563025, 27830138, 17549934, 9635551, 35440348, 33083279,
               16409768, 26366538, 12952663, 18830489, 25771409, 48266657]

CODES = {"H": "says they got hired through HN", "O": "got interviews or offers through HN, no hire said",
         "E": "says they or their company hired someone through HN", "N": "tried HN for a job or a hire, says it did not work",
         "X": "none of these"}
CHANNELS = {"W": "applied to a monthly Who is hiring post", "B": "contacted after posting in Who wants to be hired",
            "C": "a comment, Show HN or front-page post led to it", "J": "HN jobs page or YC job board", "U": "not said"}

INSTRUCTIONS = """The message above is a slice of Hacker News comments, raw and in time order, each with its thread title (#T) and the comment it replies to (#P). Each was picked by a keyword filter because it might say that someone got hired through Hacker News: the monthly "Ask HN: Who is hiring?" threads (companies post jobs), the "Who wants to be hired?" threads (people post themselves), a comment, a Show HN or a front-page post that led to a job, or HN's jobs page. Most picked comments do NOT say this; the filter is loose on purpose.

Part 1. For EVERY #C line above, write exactly one line:
USE | <comment id> | <code> | <channel>
Codes, by what the #C comment itself says:
  H = the commenter says they themselves got a job, contract, internship or freelance gig through HN (including "yes, me" or "I did, twice" in reply to a question asking if anyone got hired through HN)
  O = the commenter got interviews or offers through HN, but does not say they took a job
  E = the commenter says they or their company hired someone through HN (job posts saying "we've hired from HN before" count)
  N = the commenter tried HN to find a job or to hire, and says it did not work
  X = none of these: a job post or a résumé with no such claim, a question, a friend's or someone else's story, or anything else
Channel, for H and O only (write - for E, N and X):
  W = applied to a job in a monthly Who is hiring thread
  B = was contacted after posting in Who wants to be hired
  C = a comment, Show HN or front-page post on HN led to it
  J = HN's jobs page or the YC job board
  U = HN, but not said how
Code every #C line once, by its own text; use the parent and thread only as context (a bare "yes, I did" needs the question it answers).

Part 2. After all the USE lines, write up to 4 lines:
QUOTE | <id> | <an exact quote from an H comment, at most 20 words, copied verbatim, about getting hired through HN>
Pick the most specific or surprising ones. Skip quotes that contain a name, an email address, a company name or a link.

Rules: cite only ids that appear above. Never name a person. No markdown."""


def _cut(text: str) -> str:
    if len(text) <= LONG:
        return text
    m = re.search(CLAIM, text.lower())
    if not m or m.end() < 600:
        return text[:LONG] + " [...]"
    s = max(600, m.start() - 400)
    return text[:600] + " [...] " + text[s:s + 800] + " [...]"


def build() -> dict:
    from hns.pack import enc
    from hns.passes.longctx import ITEMS, _con, _render, _titles

    con = _con()
    src = f"read_parquet('{ITEMS}/*.parquet')"
    con.execute(f"""CREATE TEMP TABLE hn AS SELECT id, kind, parent, root, time, text FROM {src}
        WHERE time >= TIMESTAMP '{SINCE}' AND regexp_matches(lower(replace(text, 'Ask HN', '')), '{HN}')""")
    ask_s = ASK_THREADS
    ask_c = [i for (i,) in con.execute(f"SELECT id FROM hn WHERE kind = 'C' AND text LIKE '%?%' "
                                       f"AND regexp_matches(lower(text), '{ASK_COMMENT}')").fetchall()]
    con.register("ask_s", pa.table({"id": pa.array(ask_s, pa.int64())}))
    con.register("ask_c", pa.table({"id": pa.array(ask_c, pa.int64())}))
    rows = con.execute(f"""
        SELECT id, parent, root, time, text FROM hn WHERE kind = 'C' AND regexp_matches(lower(text), '{CLAIM}')
        UNION SELECT id, parent, root, time, text FROM {src} WHERE kind = 'C' AND root IN (SELECT id FROM ask_s)
        UNION SELECT id, parent, root, time, text FROM {src} WHERE kind = 'C' AND parent IN (SELECT id FROM ask_c)
        ORDER BY time, id""").fetchall()
    rows = [(i, p, r, t, _cut(x)) for i, p, r, t, x in rows]
    why = {"claim_regex": con.execute(f"SELECT count(*) FROM hn WHERE kind = 'C' AND regexp_matches(lower(text), '{CLAIM}')").fetchone()[0],
           "ask_threads": len(ask_s), "ask_comments": len(ask_c)}
    tot = dict(con.execute(f"SELECT year(time), count(*) FROM {src} WHERE kind = 'C' GROUP BY 1").fetchall())
    # HN's own hiring threads, deterministic: monthly threads and their top-level posts per year
    threads = con.execute(f"""WITH t AS (SELECT id, CASE WHEN regexp_matches(lower(split_part(text, chr(10), 1)), '\\| ask hn: who is hiring\\? \\(') THEN 'hiring'
                                   WHEN regexp_matches(lower(split_part(text, chr(10), 1)), '\\| ask hn: who wants to be hired\\? \\(') THEN 'wants' END k
                                   FROM {src} WHERE kind = 'S')
        SELECT year(c.time) y, t.k, count(DISTINCT c.root), count(*) FROM {src} c JOIN t ON c.root = t.id
        WHERE t.k IS NOT NULL AND c.kind = 'C' AND c.parent = c.root GROUP BY 1, 2 ORDER BY 1, 2""").fetchall()
    titles = _titles(con, sorted({r[2] for r in rows}))
    pids = sorted({r[1] for r in rows if r[1]})
    con.register("_p", pa.table({"id": pa.array(pids, pa.int64())}))
    pmap = {i: (k, t) for i, k, t in con.execute(f"SELECT i.id, i.kind, i.text FROM {src} i JOIN _p USING (id)").fetchall()}
    DOSSIER.mkdir(parents=True, exist_ok=True)
    for old in DOSSIER.glob("w*.txt"):
        old.unlink()
    wins = []
    size = -(-len(rows) // -(-len(rows) // WINDOW))  # even slices of at most WINDOW
    for k in range(0, len(rows), size):
        part = rows[k:k + size]
        full = [(i, p, r, t, x, (pmap.get(p) or (None, None))[1], (pmap.get(p) or (None, None))[0]) for i, p, r, t, x in part]
        body, n = _render(full, titles)
        head = ("# Hacker News comments that might say someone got hired through HN, "
                f"{part[0][3]:%Y-%m-%d} to {part[-1][3]:%Y-%m-%d} (slice {k // size + 1})\n"
                "Format: #T thread (id | date | points | title), #P the comment being replied to (cut short), "
                "#C a candidate comment (id ^parent | date | text). Long comments are cut, marked [...].\n\n")
        name = f"w{k // size + 1:02d}"
        (DOSSIER / f"{name}.txt").write_text(head + body)
        wins.append({"name": name, "comments": len(part), "from": f"{part[0][3]:%Y-%m-%d}", "to": f"{part[-1][3]:%Y-%m-%d}",
                     "est_tokens": len(enc().encode_ordinary(head + body))})
    info = {"candidates": len(rows), "why": why, "windows": wins, "est_tokens": sum(w["est_tokens"] for w in wins),
            "comments_per_year": {y: n for y, n in sorted(tot.items())},
            "candidates_per_year": dict(sorted(Counter(t.year for _, _, _, t, _ in rows).items())),
            "hn_threads": [{"year": y, "kind": k, "threads": th, "posts": n} for y, k, th, n in threads],
            "ask_story_ids": ask_s, "ask_comment_ids": ask_c}
    (DOSSIER / "hired.json").write_text(json.dumps(info, indent=1, default=str))
    return {k: info[k] for k in ("candidates", "why", "est_tokens")} | {"windows": len(wins)}


async def run(http, effort: str = "high", force: bool = False) -> dict:
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic
    from hns.prompts.p1 import WINDOW_SYSTEM

    info = json.loads((DOSSIER / "hired.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)

    async def one(w: dict) -> dict:
        p = OUT / f"{w['name']}.json"
        if p.exists() and not force:
            return json.loads(p.read_text())
        msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": (DOSSIER / f"{w['name']}.txt").read_text()},
                {"role": "user", "content": INSTRUCTIONS}]
        r = await chat(http, msgs, max_tokens=60_000, reasoning_effort=effort, cache_key=f"hired:{w['name']}",
                       est_prompt_tokens=w["est_tokens"], meta={"pass": "hired", "window": w["name"], "label": None})
        obj = {"usage": _usage(r), "finish": r.finish_reason, "raw": r.content,
               "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        _write_atomic(p, obj)
        return obj

    res = await asyncio.gather(*(one(w) for w in info["windows"]))
    return {w["name"]: {"finish": r["finish"], "usage": r["usage"]} for w, r in zip(info["windows"], res)}


EXCLUDE_QUOTES: dict[int, str] = {40937843: "names the hiring bot's account"}  # id -> why, from reading the quotes


def publish() -> dict:
    from hns.guards import is_political
    from hns.l1_report import _lookup, user_hits
    from hns.passes.longctx import ITEMS, _con
    from hns.pelican import _norm

    info = json.loads((DOSSIER / "hired.json").read_text())
    use: dict[int, tuple[str, str]] = {}
    quotes, bad = [], 0
    for w in info["windows"]:
        text = (DOSSIER / f"{w['name']}.txt").read_text()
        cids = {int(x) for x in re.findall(r"^#C (\d+)", text, re.M)}
        res = json.loads((OUT / f"{w['name']}.json").read_text())
        got = 0
        for line in (res["raw"] or "").splitlines():
            m = re.match(r"\s*USE \| (\d+) \| ([HOENX])\b(?: \| ([WBCJU-]))?", line)
            if m and int(m.group(1)) in cids:
                c = int(m.group(1))
                if c not in use:
                    use[c] = (m.group(2), m.group(3) or "-")
                    got += 1
            elif m:
                bad += 1
            q = re.match(r"\s*QUOTE \| (\d+) \| (.+)", line)
            if q:
                quotes.append((int(q.group(1)), q.group(2).strip().strip('"“”'), int(q.group(1)) in cids))
        w["tagged"], w["untagged"], w["finish"] = got, len(cids) - got, res["finish"]
    times, by, _ = _lookup(set(use) | {q for q, _, _ in quotes})
    con = _con()
    con.register("q", pa.table({"id": pa.array(sorted({q for q, _, _ in quotes}), pa.int64())}))
    item_text = dict(con.execute(f"SELECT i.id, i.text FROM read_parquet('{ITEMS}/*.parquet') i JOIN q USING (id)").fetchall())
    kept, dropped = [], Counter()
    for q, s, ok in quotes:
        why = (None if ok else "id not in its slice") or \
              ("not an H comment" if use.get(q, ("X",))[0] != "H" else None) or \
              ("not verbatim" if _norm(s) not in _norm(item_text.get(q, "")) else None) or \
              ("over 20 words" if len(s.split()) > 20 else None) or \
              ("email or link" if re.search(r"@|https?://|www\.", s) else None) or \
              ("political" if is_political(s) else None) or \
              ("username" if user_hits(s, {by[q]} if q in by else set(), set()) else None) or \
              ("excluded by hand" if q in EXCLUDE_QUOTES else None)
        if why:
            dropped[why] += 1
        else:
            kept.append({"id": q, "quote": s, "credit": "HN comment, " + datetime.fromtimestamp(times[q], timezone.utc).strftime("%B %Y")})
    per_year: dict[int, Counter] = {}
    chan: Counter = Counter()
    for c, (code, ch) in use.items():
        if c in times:
            per_year.setdefault(datetime.fromtimestamp(times[c], timezone.utc).year, Counter())[code] += 1
        if code == "H":
            chan[ch] += 1
    tot = {int(k): v for k, v in info["comments_per_year"].items()}
    # asked = an answer in a "who got hired through HN?" thread or a reply to that question; unprompted = said anywhere else
    con.register("h", pa.table({"id": pa.array([c for c, (code, _) in use.items() if code == "H"], pa.int64())}))
    asked_set = set(info["ask_story_ids"]), set(info.get("ask_comment_ids", []))
    split: dict[int, Counter] = {}
    for c, root, parent, yr in con.execute(f"SELECT i.id, i.root, i.parent, year(i.time) FROM read_parquet('{ITEMS}/*.parquet') i JOIN h USING (id)").fetchall():
        split.setdefault(yr, Counter())["asked" if root in asked_set[0] or parent in asked_set[1] else "unprompted"] += 1
    years = [{"year": y, **{k: per_year[y].get(k, 0) for k in CODES}, "H_asked": split.get(y, Counter())["asked"],
              "H_unprompted": split.get(y, Counter())["unprompted"], "H_per_million": round(per_year[y]["H"] / tot[y] * 1e6, 2)}
             for y in sorted(per_year)]
    obj = {"since": SINCE, "candidates": info["candidates"], "why": info["why"], "tagged": len(use),
           "windows": info["windows"], "totals": dict(Counter(c for c, _ in use.values())), "channels_H": dict(chan),
           "years": years, "hn_threads": info["hn_threads"], "quotes": kept, "bad_ids": bad, "dropped_quotes": dict(dropped),
           "codes": CODES, "channel_codes": CHANNELS, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (OUT / "summary.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    (OUT / "tags.json").write_text(json.dumps({str(k): v for k, v in sorted(use.items())}))
    return {k: obj[k] for k in ("candidates", "tagged", "totals", "channels_H", "years", "bad_ids", "dropped_quotes")} | {
        "untagged": sum(w["untagged"] for w in info["windows"]), "quotes": len(kept)}


SITE_OUT = RUNS.parent / "site" / "data" / "hired.json"
# Display titles for the Ask HN threads: as posted, except the hiring bot's account name and a personal name are swapped out.
TITLE_EDIT = {9888553: "Ask HN: Who's been hired through the Who is hiring threads?",
              42428507: "Ask HN: What did you post on “Who is hiring” to get hired?",
              45224171: "Ask HN: Did you get hired through 'Who wants to be hired?'",
              9635551: "Tell HN: Thank you to the person behind the hiring threads"}
# Hand checks made on run 2 (Dec 15), recorded here because the samples were read by hand.
CHECKS = {"precision": [34, 34, "random H tags read by hand that really say HN got them a job"],
          "recall": [121, 124, "comments that say it outright (a strict phrase match) that Savant tagged H"],
          "rerun": [3381, 3483, "comments tagged the same in two separate runs, of those both runs saw"]}


def site() -> dict:
    """site/data/hired.json for the Misc tab: every claim tagged H, O, E or N (item id, month, code, channel, where it was
    said), the Ask HN threads that asked, HN's monthly hiring threads, the verified quotes, checks and cost.
    No usernames and no comment text beyond the verified quotes."""
    from hns.config import RUNS as _R
    from hns.guards import is_political
    from hns.l1_report import _lookup, user_hits
    from hns.passes.longctx import ITEMS, _con, _titles

    summ = json.loads((OUT / "summary.json").read_text())
    tags = {int(k): v for k, v in json.loads((OUT / "tags.json").read_text()).items()}
    info = json.loads((DOSSIER / "hired.json").read_text())
    src = f"read_parquet('{ITEMS}/*.parquet')"
    con = _con()
    keep = {c: v for c, v in tags.items() if v[0] in "HOEN"}
    con.register("k", pa.table({"id": pa.array(sorted(keep), pa.int64())}))
    got = con.execute(f"SELECT i.id, i.time, i.root, i.parent FROM {src} i JOIN k USING (id)").fetchall()
    roots = sorted({r for _, _, r, _ in got})
    con.register("r", pa.table({"id": pa.array(roots, pa.int64())}))
    rkind = {}
    for i, head in con.execute(f"SELECT i.id, lower(split_part(i.text, chr(10), 1)) FROM {src} i JOIN r USING (id) WHERE i.kind = 'S'").fetchall():
        rkind[i] = "w" if "| ask hn: who is hiring? (" in head else "b" if "| ask hn: who wants to be hired? (" in head else None
    ask_s, ask_c = set(ASK_THREADS), set(info.get("ask_comment_ids", []))
    rows = []
    for i, t, root, parent in sorted(got, key=lambda x: (x[1], x[0])):
        code, ch = keep[i]
        where = root if root in ask_s else "q" if parent in ask_c else rkind.get(root) or "o"
        rows.append([i, f"{t:%Y-%m}", code, ch if code in "HO" else "-", where])
    # the Ask HN threads: display title (politics and names screened), date, comments in the data, claims found
    tt = _titles(con, ASK_THREADS)
    _, by, _ = _lookup(set(ASK_THREADS))
    ncom = dict(con.execute(f"SELECT root, count(*) FROM {src} WHERE kind = 'C' AND root IN ({','.join(map(str, ASK_THREADS))}) GROUP BY 1").fetchall())
    threads = []
    for s in ASK_THREADS:
        if s not in tt:
            continue
        title = TITLE_EDIT.get(s, tt[s][2])
        if is_political(title) or user_hits(title, {by.get(s, ""), "whoishiring"} - {""}, set()):
            title = "Ask HN thread"
        n = Counter(r[2] for r in rows if r[4] == s)
        threads.append({"id": s, "date": f"{tt[s][0]:%Y-%m-%d}", "title": title, "comments": ncom.get(s, 0),
                        **{k: n.get(k, 0) for k in "HOEN"}})
    threads.sort(key=lambda x: x["date"])
    # HN's monthly hiring threads: top-level posts in the biggest "Who is hiring?" and "Who wants to be hired?" thread of each month
    monthly = con.execute(f"""WITH t AS (SELECT id, time, CASE WHEN lower(split_part(text, chr(10), 1)) LIKE '%| ask hn: who is hiring? (%' THEN 'w'
                                   WHEN lower(split_part(text, chr(10), 1)) LIKE '%| ask hn: who wants to be hired? (%' THEN 'b' END k
                                   FROM {src} WHERE kind = 'S'),
        p AS (SELECT t.id, strftime(t.time, '%Y-%m') m, t.k, count(*) n FROM {src} c JOIN t ON c.root = t.id
              WHERE t.k IS NOT NULL AND c.kind = 'C' AND c.parent = c.root GROUP BY 1, 2, 3)
        SELECT m, k, arg_max(id, n), max(n) FROM p GROUP BY 1, 2 ORDER BY 1, 2""").fetchall()
    months: dict[str, dict] = {}
    for m, k, i, n in monthly:
        if n >= 20:  # a month whose official thread title didn't match leaves only a stray duplicate; show it as a gap
            months.setdefault(m, {"m": m})[k] = [n, i]
    hand = {}
    hp = OUT / "hand_tags.json"
    if hp.exists():
        h = json.loads(hp.read_text())["tags"]
        hand = {"agree": sum(tags.get(int(k), ["?"])[0] == v[0] for k, v in h.items()), "of": len(h)}
    led = [json.loads(x) for x in (_R / "ledger.jsonl").read_text().splitlines() if '"pass": "hired"' in x]
    led = [x for x in led if x.get("pass") == "hired" and x.get("ok")]
    obj = {"since": SINCE, "candidates": summ["candidates"], "why": summ["why"], "windows": len(summ["windows"]),
           "tagged": summ["tagged"], "totals": summ["totals"], "codes": {k: CODES[k] for k in "HOEN"}, "channels": CHANNELS, "rows": rows, "threads": threads,
           "monthly": list(months.values()), "comments_per_year": info["comments_per_year"], "quotes": summ["quotes"],
           "checks": CHECKS | ({"hand": [hand["agree"], hand["of"], "random candidates tagged by hand before reading Savant's tags"]} if hand else {}),
           "calls": len(led), "list_cost": round(sum(x.get("list_cost") or 0 for x in led), 2),
           "last_day": max(r[1] for r in rows), "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    SITE_OUT.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    tot = Counter(r[2] for r in rows)
    assert tot == Counter({k: v for k, v in summ["totals"].items() if k in "HOEN"}), (tot, summ["totals"])
    return {"rows": len(rows), "by_code": dict(tot), "threads": len(threads), "months": len(months), "bytes": SITE_OUT.stat().st_size,
            "where_H": dict(Counter(r[4] if isinstance(r[4], str) else "ask" for r in rows if r[2] == "H")), "checks": obj["checks"],
            "calls": obj["calls"], "list_cost": obj["list_cost"]}

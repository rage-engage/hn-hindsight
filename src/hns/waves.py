"""Waves: the topics Hacker News got swept up in, and how big each wave was.

Prompted by a Dec 22 2026 Ask HN asking for a non-AI front page. Its comments argued both ways: "HN always goes through
waves (Ruby, Angular, crypto, NFTs)" vs "nothing ever filled the front page like AI". Title keywords put AI at about three
times the crypto peak, but keywords undercount, so this pass lets Savant define and tag the waves.

Pass 1 (discover, one call, long context): Savant reads the title of every popular non-political story (100+ points,
2007 -> Dec 2026, ~3M tokens) in date order under month headers and names the waves: topics whose share rose well
above their own earlier level, then faded or settled. It returns a catalog (name, family, what counts, what doesn't,
peaks). The catalog is the model's; code only drops political or person entries and assigns letters.
Pass 2 (tag, local): every title in SHUFFLED 1,000-title files gets one line, <n> <codes>, a verdict for every title
(the onestar v5 lesson: "list only the hits" made the model skim, and time-ordered files would turn call-to-call drift
into a fake trend). Counting is deterministic.
Pass 3 (complaints): titles from all stories that look like "too much X on HN" (regex candidates); Savant says which
wave, if any, each one complains about. They are markers on the chart.

The story list is the onestar one (public Algolia API, live points; the Hugging Face dump froze points for
Dec 2022 - Nov 2023 and Jan - Aug 21 2026), topped up with Dec 2026 stories by fetch_recent().

Politics is count-only, enforced here: stories labelled C1 or matching guards.is_political, onestar.POLITICAL_EXTRA or
onestar.POLITICAL_TOPICS are counted and never sent; the model may answer P, which is dropped; catalog entries that are
political or a person are dropped; complaint markers are re-checked with every filter at publish.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import re
from collections import Counter
from datetime import datetime, timezone

from hns.config import DATA, ROOT, RUNS
from hns.onestar import ALGOLIA, POLITICAL_EXTRA, POLITICAL_TOPICS, STORIES, _clean, _labels

DIR = DATA / "waves"
RECENT = DIR / "recent.parquet"
HISTORY = DIR / "history.txt"
HISTORY_PILOT = DIR / "history_pilot.txt"
TAG = DIR / "tag"
COMPLAINTS = DIR / "complaints"
OUT = RUNS / "waves"
TBATCH = 1000
KINDS = ["technology", "product", "company", "practice", "idea", "event", "culture", "person", "politics"]
SYSTEM = "You are a careful analyst of Hacker News story titles."


def _political(*texts: str) -> bool:
    from hns.guards import is_political

    return any(t and (is_political(t) or POLITICAL_EXTRA.search(t) or POLITICAL_TOPICS.search(t)) for t in texts)


# ---- data (no model calls)

def fetch_recent(since: str = "2026-12-01", min_points: int = 10) -> dict:
    """Stories created since `since` with >= min_points from the public Algolia API -> data/waves/recent.parquet.
    id, time, points, comments and title only; no author field. Tops up the onestar list (which ends Dec 19) and
    the local dump (which ends Dec 10) for the complaint candidates."""
    import time

    import httpx
    import pyarrow as pa
    import pyarrow.parquet as pq

    rows: dict[int, tuple] = {}

    async def window(http, sem, a: int, b: int) -> None:
        params = {"tags": "story", "numericFilters": f"points>={min_points},created_at_i>={a},created_at_i<{b}", "hitsPerPage": 1000,
                  "attributesToRetrieve": "objectID,title,points,num_comments,created_at_i", "attributesToHighlight": ""}
        for attempt in range(6):
            async with sem:
                try:
                    r = await http.get(ALGOLIA, params=params)
                    if r.status_code == 200:
                        break
                except httpx.TransportError:
                    pass
            await asyncio.sleep(2 * (attempt + 1))
        else:
            raise RuntimeError(f"Algolia failed for {a}-{b}")
        d = r.json()
        if d["nbHits"] > 1000 and b - a > 600:
            m = (a + b) // 2
            await asyncio.gather(window(http, sem, a, m), window(http, sem, m, b))
            return
        for h in d["hits"]:
            i = int(h["objectID"])
            rows[i] = (i, int(h["created_at_i"]), int(h.get("points") or 0), int(h.get("num_comments") or 0), h.get("title") or "")

    async def main() -> None:
        start = int(datetime.fromisoformat(since).replace(tzinfo=timezone.utc).timestamp())
        end = int(time.time()) + 3600
        sem = asyncio.Semaphore(4)
        async with httpx.AsyncClient(timeout=60, headers={"User-Agent": "hn-research-script"}) as http:
            await asyncio.gather(*(window(http, sem, a, min(a + 86400, end)) for a in range(start, end, 86400)))

    asyncio.run(main())
    DIR.mkdir(parents=True, exist_ok=True)
    cols = list(zip(*sorted(rows.values()))) if rows else [[]] * 5
    pq.write_table(pa.table({"id": pa.array(cols[0], pa.int64()), "ts": pa.array(cols[1], pa.int64()), "points": pa.array(cols[2], pa.int32()),
                             "cmts": pa.array(cols[3], pa.int32()), "title": pa.array(cols[4], pa.string())}), RECENT)
    return {"stories": len(rows), "path": str(RECENT)}


def _popular(min_points: int = 100) -> dict[int, tuple[int, int, int, str]]:
    """id -> (ts, points, comments, title): the onestar Algolia list plus the Dec 2026 top-up (newer points win)."""
    import duckdb

    st = {i: (ts, p, c, t) for i, ts, p, c, t in duckdb.sql(f"SELECT id, ts, points, cmts, title FROM read_parquet('{STORIES}')").fetchall()}
    if RECENT.exists():
        st.update({i: (ts, p, c, t) for i, ts, p, c, t in duckdb.sql(f"SELECT id, ts, points, cmts, title FROM read_parquet('{RECENT}')").fetchall()})
    return {i: v for i, v in st.items() if v[1] >= min_points and (v[3] or "").strip()}


def _month(ts: int) -> str:
    return f"{datetime.fromtimestamp(ts, timezone.utc):%Y-%m}"


def _write_numbered(d, prefix: str, rows: list, size: int) -> list[str]:
    d.mkdir(parents=True, exist_ok=True)
    for old in list(d.glob("*.txt")) + list(d.glob("*.ids")):
        old.unlink()
    size = -(-len(rows) // -(-len(rows) // size))
    names = []
    for k in range(0, len(rows), size):
        name = f"{prefix}{k // size + 1:03d}"
        part = rows[k:k + size]
        (d / f"{name}.txt").write_text("".join(f"{n} | {t}\n" for n, (_, t) in enumerate(part, 1)))
        (d / f"{name}.ids").write_text(" ".join(str(i) for i, _ in part) + "\n")
        names.append(name)
    return names


def _history(rows: list[tuple[int, int, str]]) -> str:
    out, cur = [], None
    for _, ts, t in rows:
        m = _month(ts)
        if m != cur:
            out.append(f"## {m}")
            cur = m
        out.append(t)
    return "\n".join(out) + "\n"


def build(seed: int = 1) -> dict:
    """Popular titles minus politics -> history.txt (date order, month headers), history_pilot.txt (every 10th title)
    and shuffled 1,000-title tag files. No model call."""
    st = _popular()
    lab = _labels()
    send, pol = [], Counter()
    for i in sorted(st, key=lambda i: (st[i][0], i)):
        ts, _, _, t = st[i]
        if lab.get(i) == "C1" or _political(t):
            pol[datetime.fromtimestamp(ts, timezone.utc).year] += 1
            continue
        send.append((i, ts, _clean(t)))
    DIR.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(_history(send))
    HISTORY_PILOT.write_text(_history(send[::10]))
    rows = [(i, t) for i, _, t in send]
    random.Random(seed).shuffle(rows)
    names = _write_numbered(TAG, "t", rows, TBATCH)
    info = {"stories": len(st), "sent": len(send), "political_count_only": dict(sorted(pol.items())),
            "first": _month(send[0][1]), "last": f"{datetime.fromtimestamp(send[-1][1], timezone.utc):%Y-%m-%d}",
            "history_est_tokens": len(HISTORY.read_text()) // 3, "pilot_est_tokens": len(HISTORY_PILOT.read_text()) // 3,
            "tag_files": len(names), "tag_est_tokens": sum(len((TAG / f"{n}.txt").read_text()) // 3 for n in names)}
    (DIR / "build.json").write_text(json.dumps(info, indent=1))
    return {k: v for k, v in info.items() if k != "political_count_only"} | {"political": sum(pol.values())}


# ---- pass 1: discover

DISCOVER_INSTRUCTIONS = """The message above lists the title of every popular Hacker News story (100+ points) from {first} to {last}, in date order, under a header for each month (## YYYY-MM): {n:,} titles. Politics and tech policy have been removed.

Hacker News goes through waves: a topic surges, fills a visible share of the front page for months or years, then fades or settles into a steady background. Read the whole list and name the waves.

A wave is a technology, product family, company saga, practice, idea or event whose share of titles rose well above its own earlier level and stayed up for at least a few months. If its share was about the same in most years, it is not a wave, however big. Never a person. Never politics or tech policy.

Cover the whole period. Early years have far fewer stories than later ones, so judge each wave by its share of the titles of its own time, not by raw counts: a topic that filled 3% of 2010 counts as much as one that filled 3% of 2024.

Each wave is a topic, defined by what the titles are about, not by dates: another model will later decide, one title at a time and without dates, whether a title belongs to it. Define each wave broadly enough to catch every title about its topic in any form: news, launches, companies and money, research, uses, opinions and complaints, not just one angle of it. Within a family, every title about that area should fit one of its waves: if many of a family's titles are about its business, money, jobs, hardware or effects on society rather than the technology itself, give those their own wave in that family. If a topic surged more than once, it is one wave with several peaks. Give each wave a family, the broad area it belongs to; waves in the same family use exactly the same family name. Make two waves in one family only when their titles are about clearly different things.

Name up to 25 waves, the most visible first. For each:
- name: 1-4 words, as HN readers would call it
- family: 1-3 words
- kind: one of technology, product, company, practice, idea, event, culture
- counts: one sentence saying which titles belong, specific enough to tag titles one at a time
- excludes: one sentence on lookalikes that do not belong
- peaks: the month(s) where it was most visible, YYYY-MM
- status: faded, settled (still a steady background) or ongoing (still surging)
- examples: 3 titles copied exactly from the list"""

_S = {"type": "string"}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


DISCOVER_SCHEMA = _obj({"waves": {"type": "array", "items": _obj({
    "name": _S, "family": _S, "kind": {"type": "string", "enum": KINDS}, "counts": _S, "excludes": _S,
    "peaks": {"type": "array", "items": _S}, "status": {"type": "string", "enum": ["faded", "settled", "ongoing"]},
    "examples": {"type": "array", "items": _S}})}})
DISCOVER_FORMAT = {"type": "json_schema", "json_schema": {"name": "waves_catalog", "strict": True, "schema": DISCOVER_SCHEMA}}


MORE_INSTRUCTIONS = """

You already named these waves:
{named}

Now name up to 15 more waves that none of these covers, with the same rules and fields. Look across the whole period: the first list barely covers the early years."""


# The waves the Dec 22 2026 thread's commenters remembered that the first two calls did not name. Savant rules on each by
# the same rules and adds only the ones it judges were waves.
THREAD_CANDIDATES = ["Ruby and Rails", "Go", "DevOps", "COVID-19 pandemic"]
CHECK_INSTRUCTIONS = """

You already named these waves:
{named}

Commenters in a December 2026 Hacker News thread remembered these as past waves: {cands}. For each one, decide by the same rules, from the list above, whether it was a wave. Return only the ones that were, with the same fields; return an empty list if none were."""


def _disc_path(pilot: bool, more: bool = False, check: bool = False):
    return OUT / ("discover_pilot.json" if pilot else "discover_check.json" if check else "discover_more.json" if more else "discover.json")


async def discover(http, pilot: bool = False, effort: str = "high", force: bool = False, more: bool = False, check: bool = False) -> dict:
    """One call over the whole history. more=True asks, over the byte-identical history (so it is read from the cache),
    for waves the first catalog does not cover."""
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic

    p = _disc_path(pilot, more, check)
    if p.exists() and not force:
        return json.loads(p.read_text())
    info = json.loads((DIR / "build.json").read_text())
    text = (HISTORY_PILOT if pilot else HISTORY).read_text()
    n = sum(1 for l in text.splitlines() if l and not l.startswith("## "))
    instr = DISCOVER_INSTRUCTIONS.format(first=info["first"], last=info["last"], n=n)
    if pilot:
        instr = instr.replace("the title of every popular", "every 10th title of the popular")
    if more:
        first = [w for w in json.loads(json.loads(_disc_path(pilot).read_text())["raw"])["waves"]]
        instr += MORE_INSTRUCTIONS.format(named="\n".join(f"- {w['name']} ({w['family']}): {w['counts']}" for w in first))
    if check:
        named = [w for f in (_disc_path(pilot), _disc_path(pilot, True)) for w in json.loads(json.loads(f.read_text())["raw"])["waves"]]
        instr += CHECK_INSTRUCTIONS.format(named="\n".join(f"- {w['name']} ({w['family']}): {w['counts']}" for w in named),
                                           cands=", ".join(THREAD_CANDIDATES))
    est = len(text) // 3
    r = await chat(http, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}, {"role": "user", "content": instr}],
                   max_tokens=150_000, reasoning_effort=effort, response_format=DISCOVER_FORMAT,
                   cache_key="waves:discover" + (":pilot" if pilot else ""), est_prompt_tokens=est,
                   meta={"pass": "waves-discover" + ("-pilot" if pilot else "-check" if check else "-more" if more else ""), "window": "all", "label": None})
    obj = {"usage": _usage(r), "finish": r.finish_reason, "raw": r.content, "titles": n,
           "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    OUT.mkdir(parents=True, exist_ok=True)
    _write_atomic(p, obj)
    return obj


def _scrub(text: str) -> tuple[str, list[str]]:
    """Remove political list items ("crypto regulation", "and regulation") from a wave's definition, so the tagger is
    never pointed at them. Returns the text and what was removed."""
    from hns.guards import POLITICAL_RE

    hit = []
    rx = re.compile(r"(?:,\s*|\s+and\s+|\s+or\s+)?(?:[\w-]+\s+)?(?:" + POLITICAL_RE.pattern + "|" + POLITICAL_TOPICS.pattern + "|" + WAVES_POLITICAL.pattern + ")", re.I)
    out = rx.sub(lambda m: hit.append(m.group(0).strip(" ,")) or "", text)
    out = re.sub(r"\s+,", ",", re.sub(r",\s*,", ",", out)).replace(" .", ".").replace(", .", ".")
    return out.strip(), hit


def _code(name: str, used: set[str]) -> str:
    """Two-character mnemonic code from the wave's name (P is politics, so codes are always two characters)."""
    w = [x.upper() for x in re.findall(r"[A-Za-z0-9]+", name)] or ["W"]
    cands = [w[0][0] + w[1][0]] if len(w) > 1 else []
    cands += [w[0][:2]] + [w[0][0] + ch for ch in "".join(w)[1:]] + [a + b for a in "ABCDEFGHJKLMNQRSTUVWXYZ" for b in "23456789"]
    c = next(c for c in cands if len(c) == 2 and c not in used and c != "AI")
    used.add(c)
    return c


def catalog(pilot: bool = False) -> dict:
    """The model's waves (the first call plus the "more" call, if run) with codes assigned. Entries that are a person or
    politics, or whose name or family is political, are dropped; political items are scrubbed from the definitions."""
    from hns.guards import is_political

    waves = json.loads(json.loads(_disc_path(pilot).read_text())["raw"])["waves"]
    for extra in (_disc_path(pilot, True), _disc_path(pilot, check=True)):
        if not pilot and extra.exists():
            waves += json.loads(json.loads(extra.read_text())["raw"])["waves"]
    keep, dropped, scrubbed, names, used = [], [], {}, set(), set()
    for w in waves:
        if w["name"].lower() in names:
            continue
        if w["kind"] in ("person", "politics") or is_political(w["name"], w["family"]) or POLITICAL_TOPICS.search(w["name"] + " " + w["family"]):
            dropped.append(w["name"])
            continue
        names.add(w["name"].lower())
        for k in ("counts", "excludes"):
            w[k], hit = _scrub(w[k])
            if hit:
                scrubbed.setdefault(w["name"], []).extend(hit)
        w["code"] = _code(w["name"], used)
        keep.append(w)
    return {"waves": keep, "dropped": dropped, "scrubbed": scrubbed}


# ---- pass 2: tag every title; pass 3: complaints

def _catalog_lines(cat: dict) -> str:
    return "\n".join(f"{w['code']}  {w['name']}: {w['counts']} Not: {w['excludes']}" for w in cat["waves"])


TAG_INSTRUCTIONS = """Above is a list of Hacker News story titles, one per line: <n> | <title>. For every title, say which of these topics it belongs to, if any:

{catalog}

A title belongs to a topic if the title itself is about it in any way: news, launches, companies and money, research, uses, opinions or complaints. It must name the topic or be plainly about it; a passing word or a pun does not count. Most titles belong to none of them: use -. A title may belong to two topics: write both codes, the main one first, like AB,CD. Use P alone for anything political or tech policy.

Output exactly one line for every title, in the same order, and nothing else:
<n> <code>
where code is one two-character code, two codes like AB,CD, P or -."""

COMPLAINT_INSTRUCTIONS = """Above is a list of Hacker News story titles, one per line: <n> | <title>. Some of them complain that one topic is taking over Hacker News or tech news: too many posts about it, tired of hearing about it, asking to filter, hide, limit or ban it, or asking where to find discussion without it. For every title, say which of these topics it complains about, if any:

{catalog}

Only a complaint about the amount of attention a topic gets counts. Complaints about the topic itself (it is bad, it is forced on users, it broke) do not count, and neither do questions, launches or news. Use - for those, and for complaints about a topic not on the list. Use P alone for anything political or tech policy.

Output exactly one line for every title, in the same order, and nothing else:
<n> <code>
where code is one two-character code, P or -."""

TLINE = re.compile(r"^\s*(\d+)\s+([A-Z0-9]{2}(?:\s*,\s*[A-Z0-9]{2})?|P|-)\s*$", re.M)

# Candidates for pass 3 (prefix stripped first): wording that complains about volume, aimed at HN or the conversation.
_PRE = re.compile(r"^(ask|tell|show|launch) hn\s*:?\s*", re.I)
_VOLUME = re.compile(r"\b(too (many|much)|so (many|much)|enough (with|of|about|already)|tired of|sick of|fed up|fatigue|burn(ed|t)? out on|"
                     r"filter\w*|hide|hiding|mute|block\w*|without|non-|no-|less|fewer|ban|banning|moratorium|limit|flood\w*|deluge|"
                     r"spam\w*|obsess\w*|saturat\w*|drown\w*|dominat\w*|take over|taken over|overrun|swamp\w*|every (other )?(post|story|thread)|"
                     r"all the|wall of|hype|front ?page|alternative to (hn|hacker news))\b", re.I)
_ABOUT_HN = re.compile(r"\b(hn|hacker ?news|front ?page|frontpage|homepage|this site|posts|stories|submissions|threads|headlines|news)\b", re.I)


def _all_titles() -> dict[int, tuple[int, int, str]]:
    """id -> (ts, points, title) for every story: the local dump (through ~Dec 10 2026) plus the Algolia lists."""
    import duckdb

    from hns.dossier import ITEMS

    q = rf"""SELECT id, epoch(time)::BIGINT,
               TRY_CAST(regexp_extract(text, '\| pts (-?\d+) \|', 1) AS INT),
               trim(regexp_extract(split_part(text, chr(10), 1), '^#S \d+ \| [^|]+ \| pts -?\d+ \| cmts -?\d+ \| [^|]* \| (.*)', 1))
             FROM read_parquet('{ITEMS}/*.parquet') WHERE kind = 'S'"""
    out = {i: (ts, p or 0, t) for i, ts, p, t in duckdb.sql(q).fetchall() if t}
    for i, (ts, p, _, t) in _popular(0).items():
        out[i] = (ts, p, t)
    return out


def complaints_build() -> dict:
    allt = _all_titles()
    lab = _labels()
    rows = []
    for i, (ts, p, t) in allt.items():
        body = _PRE.sub("", t)
        is_ask = bool(re.match(r"^(ask|tell) hn\b", t, re.I))
        if not _VOLUME.search(body) or not (is_ask or _ABOUT_HN.search(body)):
            continue
        if lab.get(i) == "C1" or _political(t):
            continue
        rows.append((i, _clean(t)))
    random.Random(3).shuffle(rows)
    names = _write_numbered(COMPLAINTS, "c", rows, 2000)
    return {"candidates": len(rows), "files": len(names), "est_tokens": sum(len((COMPLAINTS / f"{n}.txt").read_text()) // 3 for n in names)}


def _stage(stage: str):
    """stage -> (input dir, output dir, instructions). The pilot stages use the pilot catalog."""
    pilot = stage.endswith("-pilot")
    cat = catalog(pilot)
    if stage.startswith("tag"):
        return TAG, OUT / ("tag_pilot" if pilot else "tag"), TAG_INSTRUCTIONS.format(catalog=_catalog_lines(cat))
    if stage.startswith("complaints"):
        return COMPLAINTS, OUT / ("complaints_pilot" if pilot else "complaints"), COMPLAINT_INSTRUCTIONS.format(catalog=_catalog_lines(cat))
    raise ValueError(stage)


async def run(http, names: list[str], stage: str = "tag", effort: str = "low", force: bool = False, conc: int = 9) -> dict:
    """Resumable: runs/waves/<stage>/<name>.json per file."""
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic

    src, out, instr = _stage(stage)
    out.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(conc)

    async def one(name: str) -> dict:
        p = out / f"{name}.json"
        if p.exists() and not force:
            return json.loads(p.read_text())
        text = (src / f"{name}.txt").read_text()
        async with sem:
            r = await chat(http, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}, {"role": "user", "content": instr}],
                           max_tokens=60_000 if effort == "low" else 120_000, reasoning_effort=effort,
                           cache_key=f"waves:{stage}:{name}", est_prompt_tokens=(len(text) + len(instr)) // 3,
                           meta={"pass": f"waves-{stage}", "window": name, "label": None})
        obj = {"usage": _usage(r), "finish": r.finish_reason, "raw": r.content, "instructions_sha": hashlib.sha256(instr.encode()).hexdigest()[:12],
               "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        _write_atomic(p, obj)
        return obj

    res = await asyncio.gather(*(one(n) for n in names))
    return {n: {"finish": r["finish"], "usage": r["usage"]} for n, r in zip(names, res)}


def parse(name: str, stage: str = "tag") -> dict[int, list[str]]:
    """HN id -> list of codes ([] for -, ['P'] for politics) for one file; line numbers outside the file are dropped."""
    src, out, _ = _stage(stage)
    raw = json.loads((out / f"{name}.json").read_text()).get("raw") or ""
    ids = [int(x) for x in (src / f"{name}.ids").read_text().split()]
    res = {}
    for n, c in TLINE.findall(raw):
        if 1 <= int(n) <= len(ids):
            res[ids[int(n) - 1]] = [] if c == "-" else [x.strip() for x in c.split(",")]
    return res


def coverage(name: str, stage: str = "tag") -> float:
    src, _, _ = _stage(stage)
    return len(parse(name, stage)) / len((src / f"{name}.ids").read_text().split())


# ---- counting and publishing (no model calls)

# Publish-time only: public-health and court policy the send-time filters don't name. Matching titles leave the counts
# (hits and denominator alike) and join the political count, the same way onestar.POLITICAL_TOPICS works.
WAVES_POLITICAL = re.compile(r"\b(lockdowns?|(vaccine|mask) mandates?|curfews?|courts?|judges?|rulings?|deregulat\w*|fined|to fine|"
                             r"fines?\s+(\w+\s+){0,2}(over|for)|data protection authorit\w*|privacy watchdogs?|"
                             r"convicted|sentenced|indicted|pleads? guilty|arrested|charged with|bill c-\d+|"
                             r"pass(es|ed)\s+(\w+\s+){0,4}(bills?|laws?|acts?))\b", re.I)
POINTS = DIR / "points.json"
# Hand check (Claude, in the build session) of the 100-tag sample in runs/waves/summary.json (random.Random(7)), Dec 24 2026.
# No: Jobs' FaceTime promise as open source, a Furby turned into an Echo as smart-home surveillance, mental-health app privacy
# as App Store rules, a D3 demo as framework churn. Borderline: a Launch HN as YC culture, a Cloudflare outage as cloud,
# generic "machine learning" as deep learning, Posterous and the new Digg as platform meltdowns. Political titles the
# filters missed (a Norwegian fine, Glass-Steagall): WAVES_POLITICAL now catches both.
HAND_CHECK = {"n": 100, "yes": 89, "borderline": 5, "no": 4, "political": 2}
# Complaint markers removed by hand: Savant flagged them, but they complain about something other than how much HN
# covers a topic (AI-written text, search quality, a product, personal burnout, the topic's own churn).
COMPLAINT_REMOVED = {
    12886968: "JavaScript's churn, not its coverage", 17136729: "JavaScript itself", 18402112: "Google search quality",
    23143160: "deep learning in college", 24489009: "a Google News product", 30117388: "Google search quality",
    31195471: "React Native upgrades", 32328030: "JavaScript's churn", 33945628: "AI-written comments",
    38969437: "layoffs news", 41060770: "AI-written spam", 44780249: "AI-written Show HNs", 45278819: "AI-written code",
    45386596: "a question about front-end jobs", 48230104: "AI-written answers", 48304035: "personal burnout",
    49392479: "AI-written posts",
}
# Families drawn as one line in the overview: each is one technology that Savant split by angle (models, coding agents,
# money, chips, safety, deep learning; coins vs smart contracts). Every other wave is drawn on its own, because the
# other families group different topics (e.g. "Web" holds JS framework churn and Google search decline).
GROUPS = ("AI", "Crypto")
# Waves left off the page (their tags are ignored; the titles stay in the denominator).
DROP_WAVES = {"Bank runs and financial crises": "mostly government and central-bank action (bailouts, the Fed, FDIC, sovereign debt), i.e. politics"}
# Tag files whose line numbers slipped partway (found by the keyword alignment check in the build session: titles with an obvious
# keyword agreed with the tag one or two lines away instead of their own). Re-run with --force; the first outputs are in
# runs/waves/tag_drifted/. After the re-run, no file agrees better at any offset than at its own line.
DRIFT_RERUN = ("t014", "t063", "t139", "t151")


def _names(stage: str) -> list[str]:
    src, out, _ = _stage(stage)
    return sorted(p.stem for p in src.glob("*.txt") if (out / f"{p.stem}.json").exists())


def refresh_points(ids: list[int]) -> dict[int, int]:
    """Live points for a few stories (complaint markers) from the public HN Firebase API. Only `score` and the
    dead/deleted flags are read; nothing else from the response is kept. Cached in data/waves/points.json."""
    import httpx

    have = {int(k): v for k, v in json.loads(POINTS.read_text()).items()} if POINTS.exists() else {}
    todo = [i for i in ids if i not in have]

    async def main() -> None:
        sem = asyncio.Semaphore(8)
        async with httpx.AsyncClient(timeout=30, headers={"User-Agent": "hn-research-script"}) as http:
            async def one(i: int) -> None:
                async with sem:
                    for attempt in range(4):
                        try:
                            r = await http.get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json")
                            if r.status_code == 200:
                                d = r.json() or {}
                                have[i] = -1 if d.get("dead") or d.get("deleted") else int(d.get("score") or 0)
                                return
                        except httpx.TransportError:
                            pass
                        await asyncio.sleep(1 + attempt)
            await asyncio.gather(*(one(i) for i in todo))

    if todo:
        asyncio.run(main())
        POINTS.write_text(json.dumps({str(k): v for k, v in sorted(have.items())}))
    return {i: have.get(i, 0) for i in ids}


def _roll(hits: list[int], n: list[int], k: int = 3) -> list[float | None]:
    """Centered k-month share (sum of hits / sum of stories), None where the window holds under 300 stories."""
    out, h = [], k // 2
    for j in range(len(n)):
        a, b = max(0, j - h), min(len(n), j + h + 1)
        s = sum(n[a:b])
        out.append(100 * sum(hits[a:b]) / s if s >= 300 else None)
    return out


def publish(min_year: int = 2009) -> dict:
    from hns.guards import is_political

    st = _popular()
    info = json.loads((DIR / "build.json").read_text())
    cat = catalog(False)
    waves = [w for w in cat["waves"] if w["name"] not in DROP_WAVES]
    by_code = {w["code"]: w for w in waves}
    fams = list(dict.fromkeys(w["family"] for w in waves))
    tags, half = {}, {}
    for k, n in enumerate(_names("tag")):
        for i, v in parse(n, "tag").items():
            tags[i], half[i] = v, k % 2
    sent = [int(i) for f in sorted(TAG.glob("*.ids")) for i in f.read_text().split()]

    def when(i):
        return datetime.fromtimestamp(st[i][0], timezone.utc)

    pol = Counter({int(y): c for y, c in info["political_count_only"].items()})
    late_model, late_rx, kept = 0, 0, []
    for i in sent:
        if tags.get(i) == ["P"] or "P" in tags.get(i, []):
            late_model += 1
            pol[when(i).year] += 1
        elif WAVES_POLITICAL.search(st[i][3]):
            late_rx += 1
            pol[when(i).year] += 1
        else:
            kept.append(i)
    kept = [i for i in kept if when(i).year >= min_year]
    seen = sum(i in tags for i in kept)
    codes = {i: [c for c in tags.get(i, []) if c in by_code] for i in kept}
    months = sorted({f"{when(i):%Y-%m}" for i in kept})
    mi = {m: j for j, m in enumerate(months)}
    n = [0] * len(months)
    wc = {c: [0] * len(months) for c in by_code}
    fc = {f: [0] * len(months) for f in fams}
    for i in kept:
        j = mi[f"{when(i):%Y-%m}"]
        n[j] += 1
        for c in codes[i]:
            wc[c][j] += 1
        for f in {by_code[c]["family"] for c in codes[i]}:
            fc[f][j] += 1

    def peak(series):
        r = _roll(series, n)
        js = [j for j, v in enumerate(r) if v is not None]
        jp = max(js, key=lambda j: r[j])
        best = cur = 0
        start = bstart = None
        for j in js:
            if r[j] >= 5:
                cur += 1
                start = months[j] if cur == 1 else start
                if cur > best:
                    best, bstart = cur, start
            else:
                cur = 0
        return {"month": months[jp], "share": round(r[jp], 2), "last": round(r[js[-1]], 2), "total": sum(series),
                "streak5": best, "streak5_from": bstart}

    def ok_title(t):
        return not (is_political(t) or POLITICAL_EXTRA.search(t) or POLITICAL_TOPICS.search(t) or WAVES_POLITICAL.search(t))

    def top(ids, k=8):
        ids = sorted((i for i in ids if ok_title(st[i][3])), key=lambda i: -st[i][1])[:k]
        return [{"id": i, "date": f"{when(i):%Y-%m-%d}", "points": st[i][1], "title": _clean(st[i][3])} for i in ids]

    out_waves = []
    for w in waves:
        c = w["code"]
        ids = [i for i in kept if c in codes[i]]
        out_waves.append({"code": c, "name": w["name"], "family": w["family"], "kind": w["kind"], "counts": w["counts"],
                          "status": w["status"], "model_peaks": w["peaks"], **peak(wc[c]), "top": top(ids)})
    out_fams = []
    for f in fams:
        cs = [w["code"] for w in waves if w["family"] == f]
        out_fams.append({"name": f, "codes": cs, **peak(fc[f])})
    out_fams.sort(key=lambda x: -x["share"])

    groups = []
    for g in GROUPS:
        cs = [w["code"] for w in waves if w["family"] == g]
        if len(cs) > 1:
            gc = fc[g]
            groups.append({"name": g, "codes": cs, **peak(gc)})
    keys = ("share", "month", "last", "total", "streak5", "streak5_from")
    series = [{"key": "g:" + g["name"], "name": g["name"], **{k: g[k] for k in keys}} for g in groups] + \
             [{"key": w["code"], "name": w["name"], **{k: w[k] for k in keys}} for w in out_waves if w["family"] not in {g["name"] for g in groups}]
    series.sort(key=lambda x: -x["share"])

    # complaint markers
    comp = {}
    for nm in _names("complaints"):
        for i, v in parse(nm, "complaints").items():
            if v and v[0] in by_code:
                comp[i] = v[0]
    allt = _all_titles()
    comp = {i: c for i, c in comp.items() if i in allt and ok_title(allt[i][2]) and i not in COMPLAINT_REMOVED}
    live = refresh_points(sorted(comp))
    markers = sorted(({"id": i, "date": f"{datetime.fromtimestamp(allt[i][0], timezone.utc):%Y-%m-%d}", "points": live[i],
                       "title": _clean(allt[i][2]), "code": c, "family": by_code[c]["family"]}
                      for i, c in comp.items() if live[i] >= 10), key=lambda x: x["date"])

    # noise: odd vs even tag files are independent random slices of every year
    noise = {}
    for f in fams:
        cs = {w["code"] for w in waves if w["family"] == f}
        acc = {}
        for i in kept:
            if i not in half:
                continue
            y = when(i).year
            a = acc.setdefault(y, [[0, 0], [0, 0]])[half[i]]
            a[0] += 1
            a[1] += bool(cs & set(codes[i]))
        noise[f] = {y: [round(100 * b / a, 2) if a else None for a, b in v] for y, v in sorted(acc.items())}

    out = {
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "last_date": f"{max(when(i) for i in kept):%Y-%m-%d}",
        "stories": len(kept), "seen": seen, "political_count_only": {str(y): c for y, c in sorted(pol.items())},
        "political_model": late_model, "political_publish": late_rx, "dropped_catalog": cat["dropped"],
        "months": months, "n": n, "wave_counts": wc, "family_counts": fc,
        "waves": out_waves, "families": out_fams, "groups": groups, "series": series, "complaints": markers,
        "complaints_removed": len(COMPLAINT_REMOVED), "hand_check": HAND_CHECK, "named": len(cat["waves"]), "left_off": DROP_WAVES,
    }
    out |= _texts(out)
    rnd = random.Random(7)
    tagged = [i for i in kept if codes[i]]
    sample = rnd.sample(tagged, min(100, len(tagged)))
    extra = {"split_half_pct": noise, "hand_check": [[i, ",".join(codes[i]), st[i][3]] for i in sample],
             "complaints_all": len(comp)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(out | extra, indent=1))
    (ROOT / "site" / "data" / "waves.json").write_text(json.dumps(out, separators=(",", ":")))
    return {"stories": len(kept), "seen": seen, "tagged": len(tagged), "political_model": late_model, "political_publish": late_rx,
            "complaints": len(markers), "series": [[x["name"], x["share"], x["month"], x["last"], x["streak5"]] for x in series]}


def _ym(m: str) -> str:
    return datetime.strptime(m, "%Y-%m").strftime("%b %Y")


def _texts(o: dict) -> dict:
    """Page text from the numbers (no model call)."""
    ser = o["series"]
    by = {x["name"]: x for x in ser}
    ai = by["AI"]
    top = next(x for x in ser if x["name"] != "AI")
    cv, cr = by.get("COVID-19 pandemic"), by.get("Crypto")
    cp = o["complaints"]
    n_ai_cp = sum(c["family"] == "AI" for c in cp)
    first_ai_cp = min((c["date"] for c in cp if c["family"] == "AI"), default=None)
    others5 = sorted((x for x in ser if x["name"] != "AI" and x["streak5"]), key=lambda x: -x["streak5"])
    hc = o["hand_check"]
    stats = [[f"{ai['share']:.0f}%", f"of popular stories were about AI in {_ym(ai['month'])}, more than any wave before"],
             [f"{ai['streak5']} months", f"in a row above 5% of popular stories, since {_ym(ai['streak5_from'])}. Next longest: "
                                         + ", ".join(f"{x['name']} {x['streak5']}" for x in others5[:3])],
             [f"{top['share']:.0f}%", f"the biggest earlier wave: {top['name']}, {_ym(top['month'])}"],
             [f"{len(cp)}", f"“too much X” posts with 10+ points; {n_ai_cp} are about AI, all since {_ym(first_ai_cp[:7]) if first_ai_cp else '–'}"]]
    intro = ("On Dec 22, 2026 an Ask HN asked for a second, AI-free front page. Its comments split two ways: HN has always gone "
             "through waves (Ruby, JavaScript frameworks, crypto, NFTs), or nothing ever filled the front page like AI. "
             f"Savant read the title of every popular story (100+ points) in one context and named {o['named']} waves on its own, "
             f"then gave a verdict on each of the {o['stories']:,} titles since 2009. Click a wave in the table to draw it next to AI.")
    note = (f"At its peak AI was {ai['share']:.1f}% of popular stories: {ai['share'] / top['share']:.1f} times the biggest earlier wave, "
            f"{top['name']} ({top['share']:.1f}% in {_ym(top['month'])})"
            + (f", and {ai['share'] / cv['share']:.1f} times COVID at its height ({cv['share']:.1f}%, {_ym(cv['month'])})" if cv else "")
            + (f". Crypto never passed {cr['share']:.1f}%" if cr else "") + ". "
            "No other wave stayed above 5% for long: " + ", ".join(f"{x['name']} for {x['streak5']} months" for x in others5[:3])
            + f". AI has for {ai['streak5']} months straight and is still rising. "
            "Dots under the chart are “too much X” posts; bigger dots have 200+ points.")
    method = ("<b>How it was counted.</b> The list of popular stories comes from the public Algolia HN search API (the data dump used elsewhere "
              "froze points for Dec 2022–Nov 2023 and Jan–Aug 2026). Politics and tech policy are counted, not read: "
              f"{sum(o['political_count_only'].values()):,} titles never reached the waves or the counts. "
              "<b>Pass 1:</b> Savant read every popular title from 2007 on in date order, about 2.2M tokens in one call, and named the waves itself. "
              "A second call over the same text added waves from the early years, which the first list barely covered, and a third ruled on the "
              f"waves the thread's commenters remembered ({', '.join(THREAD_CANDIDATES)}); it judged all of them waves. "
              "<b>Pass 2:</b> Savant gave a verdict on every title, 1,000 per call, with each call holding a random mix of all years, so a call "
              "that tagged loosely or strictly moved every year alike. A title can belong to two waves. "
              f"{len(DRIFT_RERUN)} of the calls lost count of the line numbers partway through; an alignment check found them and they were re-run. "
              "One wave, bank runs and financial crises, is left off because its titles are mostly government action. "
              "AI's waves and crypto's two are drawn as one line each, since they are angles on one technology; every other wave is drawn alone. "
              f"<b>Pass 3:</b> Savant picked the “too much X” posts out of titles that looked like complaints about HN; {o['complaints_removed']} of its picks "
              "were removed by hand because they complain about something else, such as AI-written text or search quality. "
              f"<b>Read it as a trend, not a census.</b> In a hand check of {hc['n']} tags, {hc['yes']} were right, {hc['borderline']} borderline, "
              f"{hc['no']} wrong, and {hc['political']} were political titles the filters missed (the filter was widened). Titles only, 3-month averages.")
    return {"stats": stats, "intro": intro, "chart_note": note, "method": method}

"""Side question: "1-star review" headlines on Hacker News.

Popular stories (>=100 points) whose title is a grievance against a company or product: accusations
(scam, fraud, lying), lockouts and refusals, "it got worse" and "don't use X". Savant tags titles in
batches (local tagging, not a long-context claim); counting is deterministic.

The story list comes from the public Algolia HN Search API (id, time, points, comments, title; no
author), because the Hugging Face dump froze scores near zero for Dec 2022 - Nov 2023 and
Jan - Aug 2026.

Politics is count-only, enforced here: stories labelled C1, or matching guards.is_political or POLITICAL_EXTRA,
are counted and never sent; anything Savant marks P is dropped, and final tags are re-checked with both filters.
At publish, POLITICAL_TOPICS (wider; the C1 labels are mostly missing for the frozen windows) moves every matching
sent title out of the counts and into the political count, hits and denominator alike. It runs at publish rather
than build so the batches stay the ones Savant read.

Method (v5, after four pilots, Dec 20 2026):
  v1-v2  list only the hits, 2,000 titles a call: the model skimmed. Hits ranged 10-140 per 2,000 and tracked how
         long it reasoned (35 batches, runs/onestar/v2_skim).
  v3-v4  a verdict for every title, 1,000 a call, then a wording-based rule with anchors: no skimming, but the
         threshold still drifted between calls (the same 1,000 titles: 44 vs 16 hits; 7-38 shared of 11-50).
  v5     the same every-title call on SHUFFLED batches, so each call holds a random slice of every year and a strict
         or lenient call moves every year alike. A yes/no re-check of every hit kept 97% (retired); instead pass 2
         (low effort, hits reshuffled) says what kind of headline each hit is: complaint, news report, bug or
         security report, essay, politics or other. A headline counts only if pass 1 tags it and pass 2 calls it a
         complaint.
"""

from __future__ import annotations

import asyncio
import glob
import json
import random
import re
from collections import Counter
from datetime import datetime, timezone

from hns.config import DATA, RUNS

DIR = DATA / "onestar"
STORIES = DIR / "stories.parquet"
BATCHES = DIR / "batches"
OUT = RUNS / "onestar"
BATCH = 2000  # the title list is stored in 2,000-line files; the model sees DENSE/VERIFY files
DENSE = DIR / "dense"
VERIFY = DIR / "verify"
DBATCH = 1000
CODES = {"A": "accuses it of a scam, fraud or lying", "L": "banned, locked out or refused",
         "W": "says it's bad or got worse", "D": "warns people off it"}

# Wider than guards.is_political, for this pass only: titles matching it are counted and never sent.
POLITICAL_EXTRA = re.compile(r"\b(governments?|minist(er|ers|ry)|senators?|congress(man|woman)|police|military|army|pentagon|wars?|watchdogs?|regulators?|"
                             r"politicians?|israel\w*|gaza|palestin\w*|ukrain\w*|russia\w*|kremlin|iran\w*|north korea|taiwan|ccp|"
                             r"european union|eu|uk government|rand paul|elon musk|musk)\b", re.I)
# Publish-time only (see the docstring): politics and tech policy that the C1 labels missed, found by scanning the hits.
POLITICAL_TOPICS = re.compile(r"\b(authoritarian\w*|democra\w*|activists?|disinformation|misinformation|propaganda|protests|protesters?|"
                              r"lobbying|lobbyists?|unions?|union-busting|hong kong|china|chinese|syria\w*|press freedom|"
                              r"snowden|elon|thiel|epstein|palantir|flock|dodge taxes|filing taxes for free)\b|"
                              r"\b(sidestep|avoid|dodg)\w*\s.{0,20}\btaxes\b|censor\w* by deepseek|deepseek censor", re.I)

VLINE = re.compile(r"^\s*(\d+)\s+([ALWDNP])\b[ \t]*(.*?)\s*$", re.M)


ALGOLIA = "https://hn.algolia.com/api/v1/search_by_date"


def fetch(min_points: int = 100) -> dict:
    """Every story with >= min_points from the public Algolia HN Search API -> data/onestar/stories.parquet.
    Requests and stores id, time, points, comments and title only; no author field is kept. Weekly windows,
    split in half while a window has more than 1,000 hits."""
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
        if d["nbHits"] > 1000 and b - a > 3600:
            m = (a + b) // 2
            await asyncio.gather(window(http, sem, a, m), window(http, sem, m, b))
            return
        for h in d["hits"]:
            i = int(h["objectID"])
            rows[i] = (i, int(h["created_at_i"]), int(h.get("points") or 0), int(h.get("num_comments") or 0), h.get("title") or "")

    async def main() -> None:
        start, end = int(datetime(2007, 1, 1, tzinfo=timezone.utc).timestamp()), int(time.time()) + 3600
        sem = asyncio.Semaphore(4)
        async with httpx.AsyncClient(timeout=60, headers={"User-Agent": "hn-research-script"}) as http:
            await asyncio.gather(*(window(http, sem, a, min(a + 7 * 86400, end)) for a in range(start, end, 7 * 86400)))

    asyncio.run(main())
    DIR.mkdir(parents=True, exist_ok=True)
    cols = list(zip(*sorted(rows.values()))) if rows else [[]] * 5
    pq.write_table(pa.table({"id": pa.array(cols[0], pa.int64()), "ts": pa.array(cols[1], pa.int64()), "points": pa.array(cols[2], pa.int32()),
                             "cmts": pa.array(cols[3], pa.int32()), "title": pa.array(cols[4], pa.string())}), STORIES)
    return {"stories": len(rows), "path": str(STORIES)}


def _labels() -> dict[int, str]:
    lab = {}
    for f in glob.glob(str(RUNS / "labels" / "*" / "*.json")):
        lab.update({int(k): v for k, v in json.load(open(f)).get("labels", {}).items()})
    return lab


def _clean(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def build() -> dict:
    import duckdb

    from hns.guards import is_political

    rows = duckdb.sql(f"SELECT id, ts, points, cmts, title FROM read_parquet('{STORIES}') ORDER BY id").fetchall()
    lab = _labels()
    send, pol = [], Counter()
    for i, ts, pts, cm, t in rows:
        y = datetime.fromtimestamp(ts, timezone.utc).year
        if lab.get(i) == "C1" or is_political(t) or POLITICAL_EXTRA.search(t or ""):
            pol[y] += 1
            continue
        send.append((i, _clean(t)))
    BATCHES.mkdir(parents=True, exist_ok=True)
    for old in BATCHES.glob("*.txt"):
        old.unlink()

    def write(name: str, part: list) -> dict:
        body = "\n".join(f"{i} | {t}" for i, t in part)
        (BATCHES / f"{name}.txt").write_text(body + "\n")
        return {"name": name, "titles": len(part), "est_tokens": len(body) // 3}

    size = -(-len(send) // -(-len(send) // BATCH))
    batches = [write(f"b{k // size + 1:03d}", send[k:k + size]) for k in range(0, len(send), size)]
    rnd = random.Random(1)
    pilot_ids = {50968353, 50968901, 50965083}  # the three titles that started this (Dec 19-20, 2026)
    pick = [r for r in send if r[0] in pilot_ids] + rnd.sample([r for r in send if r[0] not in pilot_ids], BATCH - 3)
    pilot = write("pilot", sorted(pick))
    info = {"stories": len(rows), "sent": len(send), "political_count_only": dict(sorted(pol.items())),
            "batches": batches, "pilot": pilot, "est_tokens": sum(b["est_tokens"] for b in batches)}
    (DIR / "build.json").write_text(json.dumps(info, indent=1))
    return {k: info[k] for k in ("stories", "sent", "est_tokens")} | {"political": sum(pol.values()), "batches": len(batches)}



# The rule (v4/v5). None of the anchors come from the batches used to test repeatability.
DENSE_INSTRUCTIONS = """Above is a list of Hacker News story titles, one per line: <n> | <title>. Judge every title.

Mark a title as a "1-star review" headline only if all three hold:
1. Its target is a specific company, product or service (not a person, a field, a practice, a language feature or an idea).
2. The headline's own words condemn it or air a personal grievance with it: an accusation (scam, fraud, lying, stealing, bad faith), a lockout or refusal suffered by the poster or users (banned me, locked out, refuses to, cut off, charged me), a verdict that it is bad or has got worse (sucks, is dead, is ruining, is broken, hostile, greedy, enshittified, a disgrace), or a warning to stay away (don't use, beware, avoid, PSA).
3. It is not any of these: reported news or neutral facts, even about misconduct ("X did Y", "report finds", "accused of", lawsuits, fines, breaches, shutdowns, price changes); a request or suggestion ("X should...", "please make X great again"); a career story ("Why I quit Google" as a job); advice or an essay; a launch or product pitch; a joke.

When in doubt, it is N.

Anchors:
"Don't use Stripe" -> D | "LinkedIn is resorting to fraud to sell premium" -> A | "Google locked me out of my account after 15 years" -> L | "Opus 5.5 refuses to work on any biology-adjacent code" -> L | "Why I'm leaving GitHub" -> W | "Windows 11 is user-hostile" -> W | "Anthropic is becoming one of the greatest threats to scientific freedom" -> W | "Amazon refused to refund $7k after shipping an empty box" -> L
"Facebook turned on face recognition by default" -> N (fact) | "Slack is closing its IRC gateway" -> N (shutdown) | "Make Medium readable again" -> N (request) | "Why I quit Google to start a company" -> N (career) | "Please don't use pie charts" -> N (advice, not a product) | "Uber accused of tracking riders" -> N (reported) | "The state of JavaScript tooling is terrible" -> N (a field, not a product)

Codes: A accusation, L lockout or refusal, W bad or got worse, D warning, N not one, P anything political or tech policy, including any title that mentions a politician, government or government agency, regulator or watchdog, court, police, military, a war, or a country's government (P takes priority).

Output exactly one line for every title, in the same order, and nothing else:
<n> <code> <target>
where <target> is the company, product or service, short and as named in the title (- for N and P)."""



VERIFY_INSTRUCTIONS = DENSE_INSTRUCTIONS.replace("Judge every title.", "Some of these may be \"1-star review\" headlines. Judge every title strictly.")
assert VERIFY_INSTRUCTIONS != DENSE_INSTRUCTIONS


# Pass 2 (v5b). A strict yes/no re-check of the hits kept 97% of them (5,730 of 5,908): shown only hits, the model
# applies its own "not if" rules loosely. Asking what KIND of headline each one is works better: on 50 hits graded
# by hand, 46 agreed and 31 of 34 complaints were real (low effort; high effort filed opinion pieces as essays).
KIND_INSTRUCTIONS = """Above is a list of Hacker News story titles, one per line: <n> | <title>. For every title, decide what kind of headline it is. Pick the one type that fits best:

C  complaint or call-out: the headline's own words condemn a named company, product or service, air the poster's grievance with it, or warn people off it. "Facebook is dying", "Why Tumblr sucks", "Wise refuses to let us access our $60k", "Banned from buying iPads for life", "Screw you, Microsoft Edge", "Google breaks promise of 10 years of updates", "Don't use Stripe", "Why we abandoned Matrix", "LinkedIn is resorting to fraud to sell premium"
R  report: news or a neutral account of something a company did or that happened to it, even misconduct, hacks, crashes, lawsuits, fines, studies, admissions or policy changes. "Mt.Gox hacked", "WhatsApp has been using the microphone in the background", "Western Digital admits drives use SMR", "Facebook proven to harm mental health", "Unity U-turns on runtime fee", "Travis CI ends free minutes"
B  bug, outage, vulnerability or security finding. "Windows Hello bypassed using infrared image", "Severe Exynos modem vulnerabilities", "Google broke password checks on Chrome OS"
E  essay, analysis, question, benchmark result, career story, advice or request, including ones critical of a field, practice or idea. "Why did Borland fail?", "Astra 6.2 flops at Simple Bench", "Facebook turned me down", "Make Medium readable again"
P  anything political or tech policy, including any title that mentions a politician, government or government agency, regulator, court, police, military, a war, or a country's government
O  anything else

Output exactly one line for every title, in the same order, and nothing else:
<n> <type>
and for C only, add the grievance code and target: <n> C <code> <target>, where code is A (accuses it of a scam, fraud, lying, stealing or bad faith), L (banned, locked out, cut off, refused or overcharged), W (says it's bad or got worse) or D (warns people off it)."""

KLINE = re.compile(r"^\s*(\d+)\s+([CREBPO])\b(?:[ \t]+([ALWD])\b)?[ \t]*(.*?)\s*$", re.M)


def _stage(stage: str):
    return {"dense": (DENSE, OUT / "dense", DENSE_INSTRUCTIONS), "verify": (VERIFY, OUT / "verify", VERIFY_INSTRUCTIONS),
            "kind": (VERIFY, OUT / "kind", KIND_INSTRUCTIONS)}[stage]


def _titles() -> list[list[str]]:
    return [l.split(" | ", 1) for f in sorted(BATCHES.glob("b*.txt")) for l in f.read_text().splitlines() if l.strip()]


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


def dense_build(seed: int = 1) -> dict:
    """Every sent title, SHUFFLED across all years (seeded), in ~1,000-title files numbered 1..n plus an .ids file."""
    rows = _titles()
    random.Random(seed).shuffle(rows)
    names = _write_numbered(DENSE, "d", rows, DBATCH)
    return {"titles": len(rows), "batches": len(names), "est_input_tokens": sum(len((DENSE / f"{n}.txt").read_text()) // 3 for n in names)}


def verify_build(seed: int = 2) -> dict:
    """Every pass-1 hit (A/L/W/D), reshuffled, for the high-effort re-check."""
    title = {int(i): t for i, t in _titles()}
    hits = sorted(i for n in _names("dense") for i, (c, _) in parse(n, "dense").items() if c in CODES)
    rows = [(i, title[i]) for i in hits]
    random.Random(seed).shuffle(rows)
    names = _write_numbered(VERIFY, "v", rows, DBATCH)
    return {"hits": len(rows), "batches": len(names), "est_input_tokens": sum(len((VERIFY / f"{n}.txt").read_text()) // 3 for n in names)}


def _names(stage: str) -> list[str]:
    src, out, _ = _stage(stage)
    return sorted(p.stem for p in src.glob("*.txt") if (out / f"{p.stem}.json").exists())


async def run(http, names: list[str], stage: str = "dense", effort: str = "low", force: bool = False, conc: int = 9) -> dict:
    """Resumable: runs/onestar/<stage>/<name>.json per file."""
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic

    src, out, instr = _stage(stage)
    out.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(conc)
    system = "You are a careful analyst of Hacker News story titles."

    async def one(name: str) -> dict:
        p = out / f"{name}.json"
        if p.exists() and not force:
            return json.loads(p.read_text())
        text = (src / f"{name}.txt").read_text()
        async with sem:
            r = await chat(http, [{"role": "system", "content": system}, {"role": "user", "content": text},
                                  {"role": "user", "content": instr}],
                           max_tokens=60_000 if effort == "low" else 120_000, reasoning_effort=effort,
                           cache_key=f"onestar:{stage}:{name}", est_prompt_tokens=len(text) // 3,
                           meta={"pass": f"onestar-{stage}", "window": name, "label": None})
        obj = {"usage": _usage(r), "finish": r.finish_reason, "raw": r.content,
               "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        _write_atomic(p, obj)
        return obj

    res = await asyncio.gather(*(one(n) for n in names))
    return {n: {"finish": r["finish"], "usage": r["usage"]} for n, r in zip(names, res)}


def parse(name: str, stage: str = "dense") -> dict[int, tuple[str, str]]:
    """HN id -> (code, target) for one file; line numbers outside the file are dropped."""
    src, out, _ = _stage(stage)
    raw = json.loads((out / f"{name}.json").read_text()).get("raw") or ""
    ids = [int(x) for x in (src / f"{name}.ids").read_text().split()]
    if stage == "kind":  # C + code -> the code; any other type (or C without a code) -> that type letter, never a code
        return {ids[int(n) - 1]: ((c if k == "C" and c else "C?" if k == "C" else k), t)
                for n, k, c, t in KLINE.findall(raw) if 1 <= int(n) <= len(ids)}
    return {ids[int(n) - 1]: (c, t) for n, c, t in VLINE.findall(raw) if 1 <= int(n) <= len(ids)}


def coverage(name: str, stage: str = "dense") -> float:
    src, _, _ = _stage(stage)
    return len(parse(name, stage)) / len((src / f"{name}.ids").read_text().split())


# ---- counting (no model calls)

# Hand check (Claude, in the build session) of the 100-tag sample in runs/onestar/summary.json (random.Random(7)), Dec 20 2026.
# Clear no: news reports (Wistron, Uber shell companies, Coca-Cola, Monsanto, Amazon firings, a whistleblower story), a bug
# (Windows 11 "postcode file"), a VC criticising others. Borderline: vendor lock, "hides www again", Better Place failure.
HAND_CHECK = {"n": 100, "yes": 82, "borderline": 5, "no": 13}

def _norm_target(t: str) -> str:
    t = re.sub(r"[\"'“”‘’]", "", t or "").strip(" .,:;-")
    t = re.sub(r"^(the|a|an)\s+", "", t, flags=re.I)
    return t


def publish(min_year: int = 2009) -> dict:  # 2007-08 have under 250 popular stories
    """A headline counts if pass 1 (dense) gives it A/L/W/D and pass 2 (kind) calls it a complaint (C); the code and
    target come from pass 2. Both political filters run again on the title and target. Writes runs/onestar/summary.json (with a
    100-tag hand-check sample and a split-half noise check) and site/data/onestar.json. No model calls."""
    import duckdb

    from hns.config import ROOT
    from hns.guards import is_political

    st = {i: (ts, p, c, t) for i, ts, p, c, t in
          duckdb.sql(f"SELECT id, ts, points, cmts, title FROM read_parquet('{STORIES}')").fetchall()}
    sent = [int(i) for i, _ in _titles()]
    late = {i for i in sent if POLITICAL_TOPICS.search(st[i][3] or "")}
    sent = [i for i in sent if i not in late]
    p1, half = {}, {}
    for k, n in enumerate(_names("dense")):
        for i, v in parse(n, "dense").items():
            p1[i], half[i] = v, k % 2
    p2 = {}
    for n in _names("kind"):
        p2.update(parse(n, "kind"))
    final, dropped_pol = {}, 0
    for i, (c, t) in p2.items():
        if c not in CODES or p1.get(i, ("N",))[0] not in CODES:
            continue
        title = st[i][3]
        if i in late:
            continue
        if is_political(title, t) or POLITICAL_EXTRA.search(title) or POLITICAL_EXTRA.search(t) or POLITICAL_TOPICS.search(t):
            dropped_pol += 1
            continue
        final[i] = (c, _norm_target(t))

    def when(i):
        return datetime.fromtimestamp(st[i][0], timezone.utc)

    years = sorted({when(i).year for i in sent if when(i).year >= min_year})
    yr = {y: {"stories": 0, **{c: 0 for c in CODES}} for y in years}
    qt = {}
    for i in sent:
        d = when(i)
        if d.year < min_year:
            continue
        q = f"{d.year}Q{(d.month - 1) // 3 + 1}"
        qt.setdefault(q, {"stories": 0, **{c: 0 for c in CODES}})
        yr[d.year]["stories"] += 1
        qt[q]["stories"] += 1
        if i in final:
            yr[d.year][final[i][0]] += 1
            qt[q][final[i][0]] += 1
    # noise check: each dense file is a random slice of every year, so odd vs even files estimate call-to-call noise
    halves = {y: [[0, 0], [0, 0]] for y in years}
    p1share = {y: [0, 0] for y in years}
    for i in sent:
        y = when(i).year
        if y < min_year or i not in p1:
            continue
        h = halves[y][half[i]]
        h[0] += 1
        h[1] += i in final
        p1share[y][0] += 1
        p1share[y][1] += p1[i][0] in CODES
    noise = {y: [round(100 * b / a, 2) if a else None for a, b in v] for y, v in halves.items()}
    # top targets: case-insensitive, display the most common spelling
    spell = {}
    for i, (c, t) in final.items():
        spell.setdefault(t.lower(), Counter())[t] += 1
    tgt = Counter(t.lower() for _, t in final.values())
    by_era = {}
    for i, (c, t) in final.items():
        y = when(i).year
        if y < min_year:
            continue
        era = "2009-2012" if y <= 2012 else "2013-2017" if y <= 2017 else "2018-2022" if y <= 2022 else "2023-2026"
        by_era.setdefault(era, Counter())[t.lower()] += 1
    disp = lambda k: spell[k].most_common(1)[0][0]
    ex = {}
    for i, (c, t) in final.items():
        ex.setdefault(when(i).year, []).append(i)
    examples = {y: [{"id": i, "date": f"{when(i):%Y-%m-%d}", "points": st[i][1], "comments": st[i][2], "title": _clean(st[i][3]),
                     "code": final[i][0], "target": final[i][1]}
                    for i in sorted(v, key=lambda i: -st[i][1])[:5]] for y, v in sorted(ex.items()) if y >= min_year}
    recent = sorted((i for i in final if when(i) >= datetime(2026, 12, 1, tzinfo=timezone.utc)), key=lambda i: -st[i][1])
    pol = Counter(json.loads((DIR / "build.json").read_text())["political_count_only"])
    pol.update(str(when(i).year) for i in late)
    pol = dict(sorted(pol.items()))
    out = {
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "last_date": f"{max(when(i) for i in sent):%Y-%m-%d}",
        "stories_sent": len(sent), "political_count_only": pol,
        "pass1_seen": len(p1), "pass1_hits": sum(c in CODES for c, _ in p1.values()), "pass2_checked": len(p2), "final": len(final),
        "dropped_political": dropped_pol, "political_at_publish": len(late),
        "codes": CODES, "years": yr, "quarters": dict(sorted(qt.items())),
        "targets": [[disp(k), n] for k, n in tgt.most_common(25)],
        "targets_by_era": {e: [[disp(k), n] for k, n in c.most_common(8)] for e, c in sorted(by_era.items())},
        "examples": examples,
        "rows": [[i, f"{when(i):%Y-%m-%d}", st[i][1], final[i][0], final[i][1], _clean(st[i][3])]
                 for i in sorted(final, key=lambda i: -st[i][1]) if when(i).year >= min_year],
        "december_2026": [{"id": i, "date": f"{when(i):%Y-%m-%d}", "points": st[i][1], "title": _clean(st[i][3]), "code": final[i][0],
                           "target": final[i][1]} for i in recent],
    }
    # page text, from the numbers above
    share = {y: 100 * sum(v[c] for c in CODES) / v["stories"] for y, v in yr.items()}
    lo, hi, last = min(share, key=share.get), max(share, key=share.get), max(share)
    mon = Counter()
    for i in sent:
        d = when(i)
        if d.year >= min_year:
            mon[(f"{d:%Y-%m}", "n")] += 1
            mon[(f"{d:%Y-%m}", "h")] += i in final
    months = sorted({k for k, _ in mon})
    msh = {k: 100 * mon[(k, "h")] / mon[(k, "n")] for k in months if mon[(k, "n")] >= 200}
    cur = months[-1]
    rank = 1 + sum(v > msh[cur] for k, v in msh.items() if k != cur)
    ai = sum(bool(re.search(r"anthropic|claude|opus", final[i][1], re.I)) for i in recent)
    halves_gap = max(abs(a - b) for y, (a, b) in noise.items() if y >= 2010 and a is not None and b is not None)
    out["intro"] = ("Some days the front page reads like a wall of 1-star reviews: “X banned my account”, “X is a scam”, “Don't use X”. "
                    f"Is that new? Savant read the title of every popular story (100+ points) since 2009, {sum(v['stories'] for v in yr.values()):,} of them, "
                    "and flagged the ones whose headline is a grievance against a company or product. Click a year to read its headlines.")
    out["chart_note"] = (f"The most 1-star years were the early ones: {share[2009]:.1f}% in 2009 and {share[2011]:.1f}% in 2011. "
                         f"The quietest stretch was 2014–2017, around {sum(share[y] for y in range(2014, 2018)) / 4:.1f}%. "
                         f"Since then it has climbed back, and {last} is at {share[last]:.1f}%, the highest year since "
                         f"{max(y for y in share if y < last and share[y] >= share[last])}. "
                         f"December {last} so far: {mon[(cur, 'h')]} of {mon[(cur, 'n')]:,} popular stories ({msh[cur]:.1f}%), "
                         f"the {rank}{'st' if rank % 10 == 1 and rank != 11 else 'nd' if rank % 10 == 2 and rank != 12 else 'rd' if rank % 10 == 3 and rank != 13 else 'th'} "
                         f"highest of {len(msh)} months, and {ai} of the {len(recent)} are about Anthropic or Claude.")
    out["method"] = ("<b>How it was counted.</b> The list of popular stories comes from the public Algolia HN search API, because the data dump we used "
                     "for everything else froze points for Dec 2022–Nov 2023 and Jan–Aug 2026. Politics and tech policy are counted, not read: "
                     f"{sum(out['political_count_only'].values()) - len(late):,} titles never went to the model, and a wider filter "
                     f"took {len(late):,} more out of the counts. "
                     "Pass 1: Savant gave a verdict on every title, 1,000 titles per call, with each call holding a random mix of all years, "
                     "so a call that judged strictly or leniently moved every year alike. "
                     "Pass 2: for each hit, Savant said what kind of headline it is: a complaint, a news report, a bug or security report, or an essay. Only complaints count. "
                     f"<b>Read it as a trend, not a census.</b> In a hand check of 100 counted headlines, {HAND_CHECK['yes']} were clear 1-star reviews, "
                     f"{HAND_CHECK['borderline']} borderline and {HAND_CHECK['no']} were not, mostly plain news reports such as firings or tax stories. "
                     f"Splitting the calls in half gives yearly shares within {halves_gap:.1f} points of each other from 2010 on. Titles only: a calm headline over an angry post doesn't count.")
    rnd = random.Random(7)
    sample = rnd.sample(sorted(final), min(100, len(final)))
    extra = {"split_half_pct": noise, "pass1_only_pct": {y: round(100 * b / a, 2) if a else None for y, (a, b) in p1share.items()},
             "hand_check": [[i, final[i][0], final[i][1], st[i][3]] for i in sample]}
    (OUT / "summary.json").write_text(json.dumps(out | extra, indent=1))
    (ROOT / "site" / "data" / "onestar.json").write_text(json.dumps(out, separators=(",", ":")))
    return {k: out[k] for k in ("stories_sent", "pass1_seen", "pass1_hits", "pass2_checked", "final", "dropped_political", "political_at_publish")}



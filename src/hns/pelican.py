"""Easter egg: the pelican test on Hacker News.

People ask each new model to "Generate an SVG of a pelican riding a bicycle" and HN judges the drawing.
This reads every HN story and comment that mentions a pelican with a bicycle since Oct 2024 in one Savant call,
and asks Savant to draw its own pelican twice: cold, and after reading all of HN's critiques.

It's small on purpose (~150K tokens) and is a bonus, not a long-context claim.

    uv run hns pelican build     # dossier + deterministic tables, no model call
    uv run hns pelican run       # 3 calls: history, cold drawing, drawing after reading
    uv run hns pelican publish   # filters, quote checks, SVG cleaning -> site/data/pelican.json, site/pelican_*.svg
"""

from __future__ import annotations

import asyncio
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import pyarrow as pa

from hns.config import DATA, ROOT, RUNS

OUT = RUNS / "pelican"
DOSSIER = DATA / "pelican"
SITE = ROOT / "site"
SINCE = "2024-10-01"
MATCH = "regexp_matches(lower(text), 'pelican') AND regexp_matches(lower(text), 'bicycl|bike|cycling')"
PROMPT = "Generate an SVG of a pelican riding a bicycle"
CACHE_KEY = "pelican:v1"

HISTORY = """The message above is every Hacker News story and comment from Oct 2024 to Dec 2026 that mentions a pelican together with a bicycle or bike, raw and in time order, after two deterministic tables. Almost all of it is about one informal benchmark: asking an AI model to "Generate an SVG of a pelican riding a bicycle" and judging the drawing.

Tell the story of that benchmark as Hacker News lived it. Write only lines in these formats, one per line, nothing else:

ORIGIN | <YYYY-MM> | <how and when the test first shows up here, one sentence> | <ids>
PHASE | <YYYY-MM>..<YYYY-MM> | <what HN was saying or doing about the test in that stretch, one or two sentences> | <ids>
LAUNCH | <model name> | <YYYY-MM> | <what HN said about that model's pelican, one sentence> | <ids>
MAXXING | <YYYY-MM> | <the suspicion that labs tune models for this test: what was claimed and how HN reacted, one sentence> | <ids>
GOOD | <one thing HN says a good pelican gets right, or a bad one gets wrong, one sentence> | <ids>
VARIANT | <another animal, vehicle or twist people proposed, for example to dodge tuning, one sentence> | <ids>
QUOTE | <id> | <an exact quote from that comment, at most 20 words, copied verbatim>
VERDICT | <one or two sentences: what the pelican test means to HN by late 2026>

Rules:
- <ids> are comma-separated ids of #T, #P or #C items above that support the line. Cite only ids that appear above.
- 4 to 8 PHASE lines covering the whole span. Up to 12 LAUNCH lines, for the launches HN argued about most. Up to 5 lines each of MAXXING, GOOD and VARIANT. Exactly 3 QUOTE lines: the funniest or sharpest.
- Never name a person: no usernames, bloggers, researchers or executives. Say "the test's creator", "a blogger" or "a commenter". Company, model and product names are fine.
- Nothing about politics.
- Plain words, no markdown."""

INFORMED = """The message above is everything Hacker News said about AI-drawn pelicans on bicycles, including what the drawings keep getting wrong.

First write up to 6 lines, each: FIX | <one thing HN criticizes in AI pelicans that you will get right> | <ids of items above that say it>
Then: """ + PROMPT + """. Put the SVG last, as one <svg>...</svg> element."""

SYSTEM = "You are a careful analyst of Hacker News discussions."


# ---------------------------------------------------------------------------------------------------- dossier
def build() -> dict:
    from hns.passes.longctx import ITEMS, _con, _finish

    con = _con()
    src = f"read_parquet('{ITEMS}/202[456]-*.parquet')"
    rows = con.execute(f"""SELECT id, parent, root, time, text FROM {src}
        WHERE kind = 'C' AND time >= TIMESTAMP '{SINCE}' AND {MATCH} ORDER BY time, id""").fetchall()
    stories = con.execute(f"""SELECT id, time, text FROM {src}
        WHERE kind = 'S' AND time >= TIMESTAMP '{SINCE}' AND {MATCH} ORDER BY time, id""").fetchall()
    quarters = con.execute(f"""SELECT year(time) || '-Q' || quarter(time) q, count(*) FILTER (WHERE kind = 'S'), count(*) FILTER (WHERE kind = 'C')
        FROM {src} WHERE time >= TIMESTAMP '{SINCE}' AND {MATCH} GROUP BY 1 ORDER BY 1""").fetchall()
    # AI model launch threads (the site's launch markers): how many comments in each mention the pelican
    launches = [r for r in json.loads((SITE / "data" / "launches.json").read_text()) if r["kind"] == "model"]
    con.register("lt", pa.table({"id": pa.array([r["id"] for r in launches], pa.int64())}))
    pel = dict(con.execute(f"""SELECT root, count(*) FROM {src} WHERE kind = 'C' AND {MATCH}
        AND root IN (SELECT id FROM lt) GROUP BY 1""").fetchall())
    have = {i for (i,) in con.execute(f"SELECT id FROM {src} WHERE id IN (SELECT id FROM lt)").fetchall()}
    lrows = [{"id": r["id"], "date": r["date"], "what": r["what"], "pelican_comments": pel.get(r["id"], 0)}
             for r in launches if r["id"] in have]
    body, meta = _finish(con, rows, 3_000_000)
    head = ["# The pelican test on Hacker News, Oct 2024 to Dec 2026",
            "Format: #T thread (id | date | points | title), #P the comment being replied to (cut short), "
            "#C a comment that mentions a pelican and a bicycle (id ^parent | date | text), #S a story that does.", "",
            "## Items per quarter (deterministic)", "quarter | stories | comments",
            *[f"{q} | {s} | {c}" for q, s, c in quarters], "",
            "## AI model launch threads and their pelican comments (deterministic)", "date | launch | thread id | comments mentioning the pelican",
            *[f"{r['date']} | {r['what']} | {r['id']} | {r['pelican_comments']}" for r in lrows], "",
            "## Stories that mention it (time order)",
            *[t.strip() for _, _, t in stories], "",
            "## Comments that mention it, with their threads (time order)"]
    text = "\n".join(head) + "\n" + body
    DOSSIER.mkdir(parents=True, exist_ok=True)
    (DOSSIER / "pelican.txt").write_text(text)
    from hns.pack import enc
    info = {"comments": len(rows), "stories": len(stories), "est_tokens": len(enc().encode_ordinary(text)),
            "quarters": [{"q": q, "stories": s, "comments": c} for q, s, c in quarters], "launches": lrows,
            "dropped_to_fit": meta.get("dropped_to_fit", 0)}
    (DOSSIER / "pelican.json").write_text(json.dumps(info, indent=1))
    return {k: v for k, v in info.items() if k not in ("quarters", "launches")}


# ---------------------------------------------------------------------------------------------------- calls
async def run(http, effort: str = "high", force: bool = False) -> dict:
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic

    text = (DOSSIER / "pelican.txt").read_text()
    est = json.loads((DOSSIER / "pelican.json").read_text())["est_tokens"]
    window = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]
    OUT.mkdir(parents=True, exist_ok=True)

    async def one(name: str, msgs: list[dict], max_tokens: int, cache: bool) -> dict:
        p = OUT / f"{name}.json"
        if p.exists() and not force:
            return json.loads(p.read_text())
        r = await chat(http, msgs, max_tokens=max_tokens, reasoning_effort=effort,
                       cache_key=CACHE_KEY if cache else None, est_prompt_tokens=est if cache else None,
                       meta={"pass": "pelican", "window": name, "label": None})
        obj = {"usage": _usage(r), "finish": r.finish_reason, "raw": r.content,
               "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        _write_atomic(p, obj)
        return obj

    # the history call first, so the drawing-after-reading call reuses its cached window
    hist = await one("history", window + [{"role": "user", "content": HISTORY}], 80_000, True)
    cold, informed = await asyncio.gather(
        one("cold", [{"role": "user", "content": PROMPT}], 60_000, False),
        one("informed", window + [{"role": "user", "content": INFORMED}], 80_000, True))
    return {"history": hist, "cold": cold, "informed": informed}


# ---------------------------------------------------------------------------------------------------- publish
# Lines we read against the comments they cite (by hand, after the run): (claim, ids read, result).
SPOT_CHECKS = [
    ("Claude Opus 5.5 at max effort ran out of its 128K output tokens while still reasoning", [49804862, 49805100], "holds"),
    ("Google had said publicly that it trained for SVG output (Gemini 4 Argon)", [50074156], "holds"),
    ("A study of 1,008 images across 48 animal-vehicle pairs found no clear pelican-specific boost", [49014502, 49010129], "holds: commenters quote the study's numbers"),
    ("A 3D ASCII pelican on a bicycle got 723 points", [50790743], "holds"),
]
# Quotes we left out by hand: id -> why.
EXCLUDE_QUOTES = {48317931: "a dark joke about AI on the battlefield: too close to the politics rule, and grim out of context"}

KINDS = ("ORIGIN", "PHASE", "LAUNCH", "MAXXING", "GOOD", "VARIANT", "QUOTE", "VERDICT", "FIX")


def parse(raw: str | None, ids: set[int]) -> tuple[list[dict], int]:
    rows, bad = [], 0
    for line in (raw or "").splitlines():
        parts = [p.strip() for p in line.strip().split("|")]
        if not parts or parts[0] not in KINDS:
            continue
        if parts[0] == "QUOTE":
            if len(parts) >= 3 and parts[1].isdigit():
                q = int(parts[1])
                bad += q not in ids
                rows.append({"k": "QUOTE", "f": ["|".join(parts[2:]).strip().strip('"“”')], "ids": [q] if q in ids else []})
            continue
        cited = [int(x) for x in re.findall(r"\b\d{7,9}\b", parts[-1])] if len(parts) > 2 else []
        bad += sum(c not in ids for c in cited)
        fields = parts[1:-1] if cited else parts[1:]
        rows.append({"k": parts[0], "f": fields, "ids": [c for c in cited if c in ids]})
    return rows, bad


def clean_svg(raw: str | None) -> str | None:
    """The last <svg> element, without scripts, event handlers, foreignObject or outside links. Must parse as XML."""
    found = re.findall(r"<svg\b.*?</svg>", raw or "", re.S | re.I)
    if not found:
        return None
    svg = found[-1]
    svg = re.sub(r"<script\b.*?</script\s*>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"<foreignObject\b.*?</foreignObject\s*>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*')", "", svg, flags=re.I)
    svg = re.sub(r"\s(?:xlink:)?href\s*=\s*(\"(?!#)[^\"]*\"|'(?!#)[^']*')", "", svg, flags=re.I)
    if "xmlns=" not in svg.split(">", 1)[0]:
        svg = svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    ET.fromstring(svg)
    return svg + "\n"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("’", "'").replace("“", '"').replace("”", '"')).strip().lower()


def publish() -> dict:
    from hns.guards import is_political
    from hns.l1_report import _lookup, user_hits
    from hns.passes.longctx import ITEMS, _con

    text = (DOSSIER / "pelican.txt").read_text()
    info = json.loads((DOSSIER / "pelican.json").read_text())
    ids = {int(x) for x in re.findall(r"^#[TCPS] (\d+)", text, re.M)}
    hist, cold, informed = (json.loads((OUT / f"{n}.json").read_text()) for n in ("history", "cold", "informed"))
    rows, bad = parse(hist["raw"], ids)
    fixes, bad_fix = parse((informed["raw"] or "").split("<svg", 1)[0], ids)
    cited = {c for r in rows + fixes for c in r["ids"]}
    times, by, _ = _lookup(cited)
    con = _con()
    con.register("q", pa.table({"id": pa.array(sorted(cited), pa.int64())}))
    item_text = dict(con.execute(f"SELECT i.id, i.text FROM read_parquet('{ITEMS}/202[456]-*.parquet') i JOIN q USING (id)").fetchall())
    dropped: dict[str, int] = {}

    def keep(r: dict) -> bool:
        why = None
        if is_political(*r["f"]):
            why = "political"
        elif user_hits(" ".join(r["f"]), {by[c] for c in r["ids"] if c in by}, set()):
            why = "username"
        elif r["k"] == "QUOTE" and not (r["ids"] and _norm(r["f"][0]) in _norm(item_text.get(r["ids"][0], ""))):
            why = "quote not verbatim"
        elif r["k"] == "QUOTE" and len(r["f"][0].split()) > 20:
            why = "quote over 20 words"
        elif r["k"] == "QUOTE" and r["ids"] and r["ids"][0] in EXCLUDE_QUOTES:
            why = "quote excluded by hand"
        if why:
            dropped[why] = dropped.get(why, 0) + 1
        return why is None

    out_rows = [r for r in rows if keep(r)]
    out_fixes = [r for r in fixes if keep(r)]
    for r in out_rows + out_fixes:  # [id, date] pairs, so the page can label each link with its month
        r["ev"] = [[c, datetime.fromtimestamp(times[c], timezone.utc).strftime("%Y-%m-%d")] for c in r["ids"] if c in times]
    for r in out_rows:
        if r["k"] == "QUOTE":
            r["credit"] = "HN comment, " + datetime.fromtimestamp(times[r["ids"][0]], timezone.utc).strftime("%B %Y")
    svgs = {}
    for name, obj in (("cold", cold), ("read", informed)):
        try:
            svg = clean_svg(obj["raw"])
        except ET.ParseError as e:
            svg, dropped[f"{name} svg did not parse"] = None, 1
            print(f"{name}: SVG did not parse: {e}")
        if svg:
            (SITE / f"pelican_{name}.svg").write_text(svg)
            svgs[name] = f"pelican_{name}.svg"
    L = info["launches"]
    by_year = {}
    for r in L:
        y = by_year.setdefault(r["date"][:4], {"launches": 0, "with_pelican": 0})
        y["launches"] += 1
        y["with_pelican"] += r["pelican_comments"] > 0
    usage = [hist["usage"], cold["usage"], informed["usage"]]
    obj = {"prompt": PROMPT, "since": SINCE, "items": info["comments"] + info["stories"], "est_tokens": info["est_tokens"],
           "quarters": info["quarters"], "launch_threads_by_year": by_year,
           "top_launch_threads": sorted([r for r in L if r["pelican_comments"]], key=lambda r: -r["pelican_comments"])[:8],
           "rows": out_rows, "fixes": out_fixes, "svgs": svgs,
           "spot_checks": [{"claim": c, "ids": i, "result": r} for c, i, r in SPOT_CHECKS], "bad_ids": bad + bad_fix, "dropped": dropped,
           "usage": usage, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (SITE / "data" / "pelican.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1))
    return {"rows": len(out_rows), "fixes": len(out_fixes), "svgs": svgs, "bad_ids": bad + bad_fix, "dropped": dropped}

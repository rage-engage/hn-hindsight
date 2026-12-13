"""New since training: can Savant work out from HN alone what a brand-new thing is?

Jev launched on HN on 2026-09-15 ("Introducing System One Models and Jev", 1,989 points), after the training data of
both Savant and the harness model ends. We build one dossier with everything HN said about it (full threads of the
stories that mention it, plus every other comment that names it, in time order, after a deterministic weekly count
table) and ask Savant, in one call, what Jev is, who made it, how it works, which projects are its relatives, what HN
compared it to, and how HN's view changed. Every line must cite comment ids from the dossier; we spot-check them.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import pyarrow as pa

from hns.config import DATA, ROOT, RUNS

OUT = RUNS / "newtech"
DOSSIER = DATA / "newtech"
PATTERN = r"(\bJev\b|\bjev\b|OpenJev|System One model|System-1 model|typesafe\.ai)"
SINCE = "2026-06-01"
STORY_MIN_POINTS = 20
BUDGET_EST = 1_600_000
# Ids we read by hand against Savant's lines (Dec 13): titles or comments that support the line.
HAND_CHECKED = {49718261, 49891203, 49829625, 49923692, 49896979, 50024913, 49816899, 50648823, 49765348}

INSTRUCTIONS = """The message above is everything Hacker News said about something called Jev, and the "System One" models around it, from mid 2026 to Dec 2026: the full threads of the stories that mention it and every other comment that names it, raw, in time order, after a table of weekly mention counts.
Lines: #T = thread title, #P = parent comment snippet, #C <id> ^<parent> | <date> | <text>.

Jev was released after your training data ends, so you can't know it from memory. Work only from this context, and say so where the context doesn't settle something.
Write these lines, citing 1-6 comment or story ids from this context on every line:
WHAT | <at most 40 words: what Jev is> | <ids>
WHO | <who made it and when it launched> | <ids>
HOW | <one technical point about how it works or what is new about it> | <ids>          (up to 6 lines)
FAMILY | <name of a related project or model> | <clone, compatible, derivative, competitor or tool> | <at most 15 words on how it relates to Jev> | <ids>   (one line per related project; group the similar tech)
COMPARE | <what HN compared it to> | <at most 20 words> | <ids>                         (up to 6 lines)
USE | <what people used it for, at most 15 words> | <ids>                                (up to 8 lines)
DOUBT | <a criticism or doubt, at most 20 words> | <ids>                                 (up to 8 lines)
PHASE | <start YYYY-MM-DD> | <end YYYY-MM-DD> | <enthusiastic|positive|mixed|skeptical|negative> | <ids> | <at most 20 words on HN's view>
UNSURE | <something this context doesn't settle, at most 20 words>                      (up to 5 lines)
No usernames. Plain text only."""


def build() -> dict:
    from hns.dossier import items_glob
    from hns.pack import TOKENS_PER_REAL, _con, _src, enc, source_files

    DOSSIER.mkdir(parents=True, exist_ok=True)
    con = _con()
    it = f"read_parquet('{items_glob()}')"
    hits = con.execute(f"""SELECT id, kind, root FROM {it} WHERE time >= TIMESTAMP '{SINCE}' AND regexp_matches(text, '{PATTERN}')""").fetchall()
    roots = sorted({r for _, k, r in hits if k == "S"} | {r for _, k, r in hits if k == "C"})
    con.register("roots", pa.table({"id": pa.array(roots, pa.int64())}))
    pts = dict(con.execute(f"SELECT s.id, s.score FROM {_src(source_files(SINCE[:7]))} s JOIN roots ON s.id = roots.id").fetchall())
    hit_ids = {i for i, _, _ in hits}
    # Full threads for stories that mention Jev (title or text) with enough points; otherwise only the matching comments.
    story_hits = {r for i, k, r in hits if k == "S"}
    full = sorted((r for r in story_hits if (pts.get(r) or 0) >= STORY_MIN_POINTS), key=lambda r: -(pts.get(r) or 0))
    E = enc()
    rows = []
    con.register("fullroots", pa.table({"id": pa.array(full, pa.int64())}))
    thread = con.execute(f"""SELECT i.id, i.kind, i.root, i.time, i.text FROM {it} i JOIN fullroots ON i.root = fullroots.id""").fetchall()
    keep = {r[0] for r in thread}
    con.register("hid", pa.table({"id": pa.array(sorted(hit_ids - keep), pa.int64())}))
    extra = con.execute(f"""SELECT i.id, i.kind, i.root, i.time, i.text FROM {it} i JOIN hid ON i.id = hid.id""").fetchall()
    # titles for the roots of the extra comments
    xroots = sorted({r for _, k, r, _, _ in extra if k == "C"} - keep)
    con.register("xr", pa.table({"id": pa.array(xroots, pa.int64())}))
    titles = dict(con.execute(f"SELECT i.id, i.text FROM {it} i JOIN xr ON i.id = xr.id WHERE i.kind = 'S'").fetchall())
    rows = thread + extra
    # Trim whole threads (lowest points first) if over budget.
    est = lambda s: int(len(E.encode_ordinary(s)) / TOKENS_PER_REAL)
    by_root: dict[int, list] = {}
    for r in rows:
        by_root.setdefault(r[2] if r[1] == "C" else r[0], []).append(r)
    order = sorted(by_root, key=lambda r: -(pts.get(r) or 0))
    chosen, total = [], 0
    sizes = {r: est("\n".join(x[4] or "" for x in by_root[r])) for r in order}
    for r in order:
        if total + sizes[r] > BUDGET_EST:
            continue
        chosen.append(r)
        total += sizes[r]
    # weekly counts table (deterministic)
    weekly = con.execute(f"""SELECT strftime(date_trunc('week', time), '%Y-%m-%d'), count(*) FILTER (WHERE kind = 'S'), count(*) FILTER (WHERE kind = 'C')
                             FROM {it} WHERE time >= TIMESTAMP '{SINCE}' AND regexp_matches(text, '{PATTERN}') GROUP BY 1 ORDER BY 1""").fetchall()
    head = ["# Subject: Jev (and the \"System One\" models around it), as discussed on Hacker News", "",
            "## Weekly mentions (deterministic)", "", "week | stories | comments"] + [f"{w} | {s} | {c}" for w, s, c in weekly]
    lines = head + ["", "## Threads and comments (time order)", ""]
    blocks = []
    for r in chosen:
        items = sorted(by_root[r], key=lambda x: (x[3], x[0]))
        story = next((x for x in items if x[1] == "S"), None)
        t0 = items[0][3]
        title = (story[4].split("\n", 1)[0] if story else titles.get(r, f"#T {r} | (thread)").split("\n", 1)[0])
        title = re.sub(r"^#S (\d+) \| ([\d-]+) \|", r"#T \1 | \2 |", title)
        body = [title] + ([story[4].split("\n", 1)[1]] if story and "\n" in story[4] else []) + [x[4] for x in items if x[1] == "C"]
        blocks.append((t0, "\n".join(body)))
    blocks.sort()
    text = "\n".join(lines) + "\n".join(b for _, b in blocks) + "\n"
    (DOSSIER / "jev.txt").write_text(text)
    meta = {"items": len(rows), "threads": len(chosen), "threads_full": len([r for r in chosen if r in full]),
            "est_tokens": est(text), "hit_items": len(hits)}
    (DOSSIER / "jev.json").write_text(json.dumps(meta))
    return meta


async def run(http, effort: str = "high") -> dict:
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic
    from hns.prompts.p1 import WINDOW_SYSTEM

    text = (DOSSIER / "jev.txt").read_text()
    meta = json.loads((DOSSIER / "jev.json").read_text())
    ids = {int(x) for x in re.findall(r"^#[TCP] (\d+)", text, re.M)}
    msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text},
            {"role": "user", "content": INSTRUCTIONS}]
    r = await chat(http, msgs, max_tokens=150_000, reasoning_effort=effort, cache_key="newtech:jev",
                   est_prompt_tokens=meta["est_tokens"], meta={"pass": "newtech", "window": "jev", "label": None})
    rows, bad = [], 0
    for line in (r.content or "").splitlines():
        parts = [p.strip() for p in line.strip().split("|")]
        if not parts or parts[0] not in ("WHAT", "WHO", "HOW", "FAMILY", "COMPARE", "USE", "DOUBT", "PHASE", "UNSURE"):
            continue
        cited = [int(x) for x in re.findall(r"\b\d{7,9}\b", " ".join(parts[1:]))]
        bad += sum(c not in ids for c in cited)
        rows.append({"k": parts[0], "f": [p for p in parts[1:] if not re.fullmatch(r"[\d ,]+", p)], "ids": [c for c in cited if c in ids]})
    obj = {"usage": _usage(r), "bad_ids": bad, "rows": rows, "raw": r.content,
           "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "dossier": meta}
    OUT.mkdir(parents=True, exist_ok=True)
    _write_atomic(OUT / "jev.json", obj)
    return obj


def publish() -> dict:
    """Write site/data/newtech.json (Savant's lines with their cited ids and dates) — no usernames, no comment text."""
    from hns.l1_report import _lookup

    obj = json.loads((OUT / "jev.json").read_text())
    ids = {i for r in obj["rows"] for i in r["ids"]}
    times, _, _ = _lookup(ids)
    ym = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
    meta = json.loads((DOSSIER / "jev.json").read_text())
    weekly = [l.split(" | ") for l in (DOSSIER / "jev.txt").read_text().split("## Threads")[0].splitlines() if re.match(r"^\d{4}-\d{2}-\d{2} \| ", l)]
    rows = []
    for r in obj["rows"]:
        f, ids_, check = list(r["f"]), list(r["ids"]), None
        joined = " ".join(f)
        if r["k"] == "WHO":   # our rules: no individual people; and one citation was unrelated (checked by hand)
            f, ids_, check = ["TypeSafe AI, a startup; Jev launched publicly on Hacker News on 2026-09-15."], [49717558], "corrected"
        elif r["k"] == "HOW" and "noul" in joined:
            check = "inference: the cited thread asks what 'noul' means; reading it as Bernoulli is Savant's guess"
        elif r["k"] == "DOUBT" and "paid promotion" in joined:
            f, ids_, check = ["A December thread on a marketing agency's case study said Jev's launch was a paid campaign on X; commenters asked whether its HN attention was organic."], [50772169, 50772323, 50772581], "spot-checked"
        elif any(i in HAND_CHECKED for i in ids_):
            check = "spot-checked"
        rows.append({"k": r["k"], "f": f, "check": check, "ev": [[i, ym(times[i])] for i in ids_ if i in times]})
    extra = {50772323, 50772581} - set(times)
    if extra:
        t2, _, _ = _lookup(extra)
        times |= t2
        for row in rows:
            row["ev"] = row["ev"] or []
        rows = [row | {"ev": [[i, ym(times[i])] for i in [e[0] for e in row["ev"]] + ([50772323, 50772581] if row["check"] == "spot-checked" and row["k"] == "DOUBT" and "marketing agency" in row["f"][0] else []) if i in times]} for row in rows]
    out = {"subject": "Jev", "launch": "2026-09-15", "dossier": meta, "usage": obj["usage"], "bad_ids": obj["bad_ids"],
           "weekly": [[w, int(a), int(b)] for w, a, b in weekly], "rows": rows}
    (ROOT / "site" / "data" / "newtech.json").write_text(json.dumps(out))
    return out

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

# Deep dives. Jev came first (Gio's pick). The others follow one rule: from the discovery list, the most-discussed
# item (HN items since 2026-06 naming it) in each of the ten families whose top item is most discussed, skipping
# generic words. Where the item is one release of a line, the subject is the line. Patterns are case-sensitive.
SUBJECTS = {
    "jev": {"name": "Jev", "family": "Decision models", "about": 'Jev (and the "System One" models around it)',
            "pattern": PATTERN, "since": SINCE, "ask": 'Jev from the company TypeSafe AI, and TypeSafe\'s "System One" models'},
    "claude5": {"name": "Claude Fable 5 and Mythos 5", "family": "Anthropic Claude models",
                "about": "Anthropic's Claude Fable 5 and Claude Mythos 5 models and their point releases",
                "pattern": r"(\bFable 5|\bMythos 5|Claude Fable|Claude Mythos)", "since": "2026-01-01",
                "ask": "Anthropic's Claude Fable 5 and Claude Mythos 5 models"},
    "gpt6": {"name": "GPT-5.6 and GPT-6", "family": "OpenAI frontier models",
             "about": "OpenAI's GPT-5.6 and GPT-6 models (Sol, Luna, Astra, Terra variants)",
             "pattern": r"(GPT-5\.6|GPT-6)", "since": "2026-01-01",
             "ask": "OpenAI's GPT-5.6 and GPT-6 models, and their Sol, Luna, Astra and Terra variants"},
    "gemini4": {"name": "Gemini 4", "family": "Google Gemini models",
                "about": "Google's Gemini 4 models (Argon, Carbon, Hydrogen, Neon)",
                "pattern": r"\bGemini 4\b", "since": "2026-01-01",
                "ask": "Google's Gemini 4 models: Gemini 4 Argon, Carbon, Hydrogen and Neon"},
    "muse": {"name": "Meta Muse", "family": "Meta Muse",
             "about": "Meta's Muse models (Muse Spark, Muse Wonder, Muse Ember and the rest of the line)",
             "pattern": r"(Muse Spark|Muse Wonder|Muse Ember|Muse Gadgets|Meta Muse|Meta's Muse|Muse models?\b)",
             "since": "2026-01-01", "ask": "Meta's Muse models, such as Muse Spark and Muse Wonder"},
    "kimik3": {"name": "Kimi K3", "family": "Open-weight model families", "about": "Kimi K3 and its variants",
               "pattern": r"Kimi K3", "since": "2026-01-01", "ask": "Kimi K3, the model from Moonshot AI"},
    "rtxspark": {"name": "RTX Spark", "family": "AI hardware", "about": "RTX Spark",
                 "pattern": r"RTX Spark", "since": "2026-01-01", "ask": "Nvidia's RTX Spark"},
    "cowork": {"name": "Claude Cowork", "family": "Anthropic Claude products", "about": "Anthropic's Claude Cowork",
               "pattern": r"(Claude Cowork|\bCowork\b)", "since": "2026-01-01", "ask": "Anthropic's Claude Cowork"},
    "chatgptwork": {"name": "ChatGPT Work", "family": "OpenAI products", "about": "OpenAI's ChatGPT Work",
                    "pattern": r"ChatGPT Work\b", "since": "2026-01-01", "ask": "OpenAI's ChatGPT Work"},
    "inkling2": {"name": "Inkling 2", "family": "Small and local models", "about": "Inkling 2 (Inkling 2 Mini, Inkling 2 Small)",
                 "pattern": r"Inkling 2", "since": "2026-01-01", "ask": "the Inkling 2 models (Inkling 2 Mini and Inkling 2 Small)"},
}
SUBJECT_BUDGET = 800_000   # est tokens per dossier, so five run at once under the 5M in-flight limit

GENERIC_INSTRUCTIONS = """The message above is everything Hacker News said in 2026 about {about}: the full threads of the stories that mention it and every other comment that names it, raw, in time order, after a table of weekly mention counts.
Lines: #T = thread title, #P = parent comment snippet, #C <id> ^<parent> | <date> | <text>.

{name} is probably newer than your training data, so work only from this context, and say so where the context doesn't settle something.
Write these lines, citing 1-6 comment or story ids from this context on every line:
WHAT | <at most 40 words: what {name} is> | <ids>
WHO | <which company or lab made it and when it launched; no individual people's names> | <ids>
HOW | <one technical point about how it works or what is new about it> | <ids>          (up to 6 lines)
FAMILY | <name of a related project, model or product> | <clone, compatible, derivative, competitor or tool> | <at most 15 words on how it relates to {name}> | <ids>   (one line per related thing; group the similar tech)
COMPARE | <what HN compared it to> | <at most 20 words> | <ids>                         (up to 6 lines)
USE | <what people used it for, at most 15 words> | <ids>                                (up to 8 lines)
DOUBT | <a criticism or doubt, at most 20 words> | <ids>                                 (up to 8 lines)
PHASE | <start YYYY-MM-DD> | <end YYYY-MM-DD> | <enthusiastic|positive|mixed|skeptical|negative> | <ids> | <at most 20 words on HN's view>
UNSURE | <something this context doesn't settle, at most 20 words>                      (up to 5 lines)
No usernames, no individual people's names, nothing about politics or government. Plain text only."""


def build(sid: str = "jev") -> dict:
    from hns.dossier import items_glob
    from hns.pack import TOKENS_PER_REAL, _con, _src, enc, source_files

    S = SUBJECTS[sid]
    pat, since = S["pattern"].replace("'", "''"), S["since"]
    budget = BUDGET_EST if sid == "jev" else SUBJECT_BUDGET
    DOSSIER.mkdir(parents=True, exist_ok=True)
    con = _con()
    it = f"read_parquet('{items_glob()}')"
    hits = con.execute(f"""SELECT id, kind, root FROM {it} WHERE time >= TIMESTAMP '{since}' AND regexp_matches(text, '{pat}')""").fetchall()
    roots = sorted({r for _, k, r in hits if k == "S"} | {r for _, k, r in hits if k == "C"})
    con.register("roots", pa.table({"id": pa.array(roots, pa.int64())}))
    pts = dict(con.execute(f"SELECT s.id, s.score FROM {_src(source_files(since[:7]))} s JOIN roots ON s.id = roots.id").fetchall())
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
        if total + sizes[r] > budget:
            continue
        chosen.append(r)
        total += sizes[r]
    # weekly counts table (deterministic)
    weekly = con.execute(f"""SELECT strftime(date_trunc('week', time), '%Y-%m-%d'), count(*) FILTER (WHERE kind = 'S'), count(*) FILTER (WHERE kind = 'C')
                             FROM {it} WHERE time >= TIMESTAMP '{since}' AND regexp_matches(text, '{pat}') GROUP BY 1 ORDER BY 1""").fetchall()
    head = [f"# Subject: {S['about']}, as discussed on Hacker News", "",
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
    (DOSSIER / f"{sid}.txt").write_text(text)
    meta = {"items": len(rows), "threads": len(chosen), "threads_full": len([r for r in chosen if r in full]),
            "est_tokens": est(text), "hit_items": len(hits)}
    (DOSSIER / f"{sid}.json").write_text(json.dumps(meta))
    return meta


async def run(http, effort: str = "high", sid: str = "jev") -> dict:
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic
    from hns.prompts.p1 import WINDOW_SYSTEM

    S = SUBJECTS[sid]
    text = (DOSSIER / f"{sid}.txt").read_text()
    meta = json.loads((DOSSIER / f"{sid}.json").read_text())
    instr = INSTRUCTIONS if sid == "jev" else GENERIC_INSTRUCTIONS.format(about=S["about"], name=S["name"])
    ids = {int(x) for x in re.findall(r"^#[TCP] (\d+)", text, re.M)}
    msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text},
            {"role": "user", "content": instr}]
    r = await chat(http, msgs, max_tokens=150_000, reasoning_effort=effort, cache_key=f"newtech:{sid}",
                   est_prompt_tokens=meta["est_tokens"], meta={"pass": "newtech", "window": sid, "label": None})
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
    _write_atomic(OUT / f"{sid}.json", obj)
    return obj


# Spot-checks: ids we opened and read against Savant's line (by hand, after each run). A line citing one is marked.
SPOT_CHECKED: dict[str, set[int]] = {"jev": HAND_CHECKED}
# Our judgment of each closed-book answer against what HN's text supports: (verdict, note).
CLOSED_VERDICT: dict[str, tuple[str, str]] = {
    "jev": ("wrong", "It described a tax and accounting agent. HN's text says Jev is a decision model."),
    "claude5": ("unknown", "Said the names don't match any Claude model it knows, and didn't guess."),
    "gpt6": ("unknown", "Said it has no reliable information on GPT-5.6, GPT-6 or the variants."),
    "gemini4": ("unknown", "Listed the Gemini families it knows, up to Gemini 3 Pro, and couldn't confirm these four."),
    "muse": ("unknown", "Said it has no reliable knowledge of Meta Muse models."),
    "kimik3": ("unknown", "Knew Kimi K2, but not K3."),
    "rtxspark": ("unknown", "Knew DGX Spark, but not an RTX Spark."),
    "cowork": ("unknown", "Answered with the single word UNKNOWN."),
    "chatgptwork": ("unknown", "Said it doesn't know a product by that name."),
    "inkling2": ("unknown", "Said it doesn't know models by those names."),
}
# Lines we corrected after a spot-check: (subject, kind, substring of the line) -> replacement fields and ids.
CORRECTIONS: dict[tuple[str, str, str], dict] = {
    # cited an unrelated story (Siri delay); "Windows support following later" isn't in the cited items
    ("cowork", "WHO", "Anthropic made it"): {"f": ["Anthropic; it launched on 2026-01-12 in the Claude desktop app."], "ids": [46593022]},
    # Carbon's launch thread is 2026-10-28, not November; Hydrogen and Neon dates aren't in the cited items
    ("gemini4", "WHO", "Google DeepMind. Argon"): {"f": ["Google DeepMind. Gemini 4 Argon was announced on 2026-09-30 and launched on 2026-10-13; Gemini 4 Carbon followed on 2026-10-28."],
                                                  "ids": [49913571, 50073879, 50276792]},
}
# Lines (not ids: launch stories are cited by many lines) whose cited items we read by hand: (subject, kind, line prefix).
SPOT_LINES: set[tuple[str, str, str]] = {
    ("claude5", "WHAT", "Claude Fable 5 is Anthropic"),   # launch post quoted in 48456104: same underlying model, extra safety measures on Fable 5
    ("claude5", "WHO", "Anthropic, a US AI lab"),         # 48456104, 48463811 titles, 2026-06-09
    ("kimik3", "WHAT", "Open-weight frontier LLM"),       # 48935342: 2.8T params, 1M context, native vision; 49065752: text, images, video
    ("kimik3", "WHO", "Made by Moonshot AI"),             # 48935342 (Jul 16), 49065752 (HF, Jul 27)
    ("cowork", "WHAT", "Anthropic's general-purpose agent"),  # 46593022 "Claude Code for the rest of your work"; 47218288 VM bundle
    ("muse", "WHAT", "Meta's proprietary model family"),  # 47692102 Muse Spark, 50429024 Muse Ember, 49615537 Muse agent
    ("muse", "WHO", "Meta, through Meta Superintelligence Labs"),  # 47692102, 47692043 (2026-04-08)
    ("gpt6", "WHAT", "OpenAI's frontier large language model"),   # titles 48689028 (5.6 Sol preview), 48849066 (5.6), 49554643 (6 Astra)
    ("gpt6", "WHO", "Built by OpenAI"),                   # 48849066 (2026-07-09), 49554643 (2026-09-03), 49805509 (Sol and Luna)
    ("gemini4", "WHAT", "Google's Gemini 4 family"),      # 49913571: "output token limit to an industry-leading 1M tokens"; titles
    ("rtxspark", "WHAT", "An Nvidia Arm-based"),          # 48352693: 20-core Grace CPU; 128GB unified memory in the launch threads
    ("rtxspark", "WHO", "Made by Nvidia with Microsoft and MediaTek"),  # 48352693 MediaTek; 48424605 OEM list; 50118565 released 2026-10-16
    ("chatgptwork", "WHO", "Made by OpenAI"),             # 48849059 openai.com "ChatGPT Work", 2026-07-09
    ("inkling2", "WHO", "Thinking Machines"),             # 50386338, 50581260 thinkingmachines.ai titles
}


def _jev_row(r: dict) -> tuple[list, list, str | None]:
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
    return f, ids_, check


def publish() -> dict:
    """Write site/data/newtech.json: every deep dive (Savant's lines with cited ids and dates, its closed-book answer
    and our verdict on it), plus the closed-book check of the discovery list. No usernames, no comment text."""
    from hns.guards import is_political
    from hns.l1_report import _lookup

    sids = [sid for sid in SUBJECTS if (OUT / f"{sid}.json").exists()]
    objs = {sid: json.loads((OUT / f"{sid}.json").read_text()) for sid in sids}
    ids = {i for o in objs.values() for r in o["rows"] for i in r["ids"]} | {50772169, 50772323, 50772581}
    times, _, _ = _lookup(ids)
    ymd = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
    cbs = json.loads((OUT / "closedbook_subjects.json").read_text()) if (OUT / "closedbook_subjects.json").exists() else {}
    cb = json.loads((OUT / "closedbook.json").read_text()) if (OUT / "closedbook.json").exists() else None
    subjects = []
    for sid in sids:
        S, o = SUBJECTS[sid], objs[sid]
        meta = json.loads((DOSSIER / f"{sid}.json").read_text())
        rows = []
        for r in o["rows"]:
            if sid == "jev":
                f, ids_, check = _jev_row(r)
            else:
                f, ids_, check = list(r["f"]), list(r["ids"]), None
                if is_political(" ".join(f)):     # politics is count-only, enforced here too
                    continue
                for (csid, kind, sub), fix in CORRECTIONS.items():
                    if csid == sid and kind == r["k"] and sub in " ".join(r["f"]):
                        f, ids_, check = fix["f"], fix["ids"], fix.get("check", "corrected")
                if check is None and any(c == sid and k == r["k"] and " ".join(r["f"]).startswith(pre) for c, k, pre in SPOT_LINES):
                    check = "spot-checked"
            rows.append({"k": r["k"], "f": f, "check": check, "ev": [[i, ymd(times[i])] for i in ids_ if i in times]})
        text = (DOSSIER / f"{sid}.txt").read_text()
        weekly = [[w, int(a), int(c)] for w, a, c in (l.split(" | ") for l in text.split("## Threads")[0].splitlines()
                                                      if re.match(r"^\d{4}-\d{2}-\d{2} \| ", l))]
        while weekly and weekly[0][1] + weekly[0][2] == 0:
            weekly.pop(0)
        if sid == "jev":
            answer = re.sub(r"^1\.\s*", "", re.split(r"\n\s*2\.", (cb or {}).get("jev_answer") or "")[0].strip()) if cb else None
        else:
            answer = cbs.get(sid, {}).get("answer")
        v = CLOSED_VERDICT.get(sid)
        subjects.append({"id": sid, "name": S["name"], "family": S["family"], "ask": S["ask"], "dossier": meta,
                         "usage": o["usage"], "bad_ids": o["bad_ids"],
                         "cited": o["bad_ids"] + sum(len(r["ids"]) for r in o["rows"]), "weekly": weekly, "rows": rows,
                         "closed": {"answer": answer, "verdict": v[0] if v else None, "note": v[1] if v else None}})
    out = {"subjects": subjects}
    if cb:
        known = [{"name": n, "month": r["month"], "first_hn": r["first_hn"], "month_ok": r["month_ok"]}
                 for n, r in cb["rows"].items() if r["said"] == "KNOWN"]
        cost = sum(u.get("list_cost") or 0 for u in cb["usage"]) + sum((c["usage"].get("list_cost") or 0) for c in cbs.values())
        out["closed_book"] = {"asked": cb["asked"], "answered": cb["answered"],
                              "unknown": sum(r["said"] == "UNKNOWN" for r in cb["rows"].values()), "known": known,
                              "cost": round(cost, 4)}
    (ROOT / "site" / "data" / "newtech.json").write_text(json.dumps(out))
    return out


# ---------------------------------------------------------------- discovery without a name list

DISCOVER_INSTRUCTIONS = """Above is every Hacker News story with 100+ points from 2026-06-01 to 2026-12-10, on every topic, one per line: #S <id> | <date> | pts <points> | <title>.
Your training data ends before this period, so some AI models, products, companies and techniques here are new to you.

List every AI model, AI product, AI company or AI technique that appears to be NEW in this period (first released or first discussed in these months), not ones you already knew. Group them by what they are.
One line each:
NEW | <name> | <model|product|company|technique|benchmark|other> | <group: the family or category it belongs to> | <maker if the titles say, else -> | <at most 15 words: what it is, from the titles> | <1-4 story ids>
Then one line per group:
GROUP | <group> | <at most 25 words: what ties these together>
Only list what the titles support. Put "?" after a name if you're not sure it's new. No people, nothing political. Plain text only."""


async def discover(http) -> dict:
    from hns.ai_select import mentions_ai
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic
    from hns.prompts.p1 import WINDOW_SYSTEM

    text = (DOSSIER / "titles_2026h2.txt").read_text()
    ids = {int(x) for x in re.findall(r"^#S (\d+)", text, re.M)}
    titles = dict(re.findall(r"^#S (\d+) \| [^|]+\| pts \d+ \| (.*)$", text, re.M))
    msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text},
            {"role": "user", "content": DISCOVER_INSTRUCTIONS}]
    r = await chat(http, msgs, max_tokens=80_000, reasoning_effort="high", cache_key="newtech:discover",
                   est_prompt_tokens=len(text) // 4, meta={"pass": "newtech", "window": "discover", "label": None})
    new, groups, bad = [], [], 0
    for line in (r.content or "").splitlines():
        p = [x.strip() for x in line.strip().split("|")]
        if p[0] == "NEW" and len(p) >= 7:
            cited = [int(x) for x in re.findall(r"\d{7,9}", p[6])]
            bad += sum(c not in ids for c in cited)
            cited = [c for c in cited if c in ids]
            # Would our fixed AI name list (used to select AI Pulse comments) have caught it? Check the name and its stories.
            caught = mentions_ai(p[1].rstrip("?")) or any(mentions_ai(titles.get(str(c), "")) for c in cited)
            new.append({"name": p[1], "kind": p[2], "group": p[3], "maker": p[4], "what": p[5], "ids": cited, "keyword_list_caught": caught})
        elif p[0] == "GROUP" and len(p) >= 3:
            groups.append({"group": p[1], "why": p[2]})
    obj = {"usage": _usage(r), "bad_ids": bad, "new": new, "groups": groups, "raw": r.content,
           "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    OUT.mkdir(parents=True, exist_ok=True)
    _write_atomic(OUT / "discover.json", obj)
    return obj


def publish_discover() -> dict:
    """site/data/newtech_discover.json: Savant's list of new AI things (names, groups, story links). No people."""
    from hns.guards import is_political
    from hns.l1_report import _lookup

    o = json.loads((OUT / "discover.json").read_text())
    ids = {i for n in o["new"] for i in n["ids"]}
    times, _, _ = _lookup(ids)
    d = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
    new = [{"name": n["name"], "kind": n["kind"], "group": n["group"], "what": n["what"],
            "ev": [[i, d(times[i])] for i in n["ids"] if i in times], "kw": n["keyword_list_caught"]}
           for n in o["new"] if not is_political(n["name"] + " " + n["what"])]
    out = {"usage": o["usage"], "bad_ids": o["bad_ids"], "groups": o["groups"], "new": new,
           "missed_by_keywords": sum(not n["kw"] for n in new)}
    (ROOT / "site" / "data" / "newtech_discover.json").write_text(json.dumps(out))
    return out


# --- closed-book control: does Savant know these things without the HN text? ---------------------------------------
CLOSED_SYSTEM = "Answer from your own training knowledge only. You have no tools, no web access and no documents."
CLOSED_JEV = """From your own knowledge only (no documents are provided):
1. What is "Jev" from the company TypeSafe AI, and what are TypeSafe's "System One" models? If you do not know, write UNKNOWN rather than guessing.
2. What is the most recent month and year you have reliable knowledge of (your training data cutoff)?
Answer in at most 120 words."""
CLOSED_LIST = """From your own knowledge only (no documents are provided), go through every name below. Each is an AI model, product, tool or announcement.
For each one write exactly one line, either
KNOWN | <name> | <release month YYYY-MM> | <what it is, 12 words max>
or
UNKNOWN | <name>
Write KNOWN only if you have specific knowledge of this exact thing from your training. Do not infer from the name. One line per name, every name, in the order given.

Names:
"""
CLOSED_BATCH = 50


def _month_gap(a: str, b: str) -> int:
    return abs((int(a[:4]) * 12 + int(a[5:7])) - (int(b[:4]) * 12 + int(b[5:7])))


async def closedbook(http) -> dict:
    """Ask Savant about Jev and every discovered name with NO Hacker News text. A KNOWN answer counts as real knowledge
    only if its release month is within one month of the first HN story about it."""
    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic

    sys_ = {"role": "system", "content": CLOSED_SYSTEM}
    jev = await chat(http, [sys_, {"role": "user", "content": CLOSED_JEV}], max_tokens=20_000, reasoning_effort="high",
                     meta={"pass": "newtech", "window": "closedbook-jev", "label": None})
    new = json.loads((ROOT / "site" / "data" / "newtech_discover.json").read_text())["new"]
    first = {n["name"]: min(d for _, d in n["ev"]) for n in new if n["ev"]}
    names = [n["name"] for n in new]
    rows, usage = {}, [_usage(jev)]
    for b in range(0, len(names), CLOSED_BATCH):
        chunk = names[b:b + CLOSED_BATCH]
        r = await chat(http, [sys_, {"role": "user", "content": CLOSED_LIST + "\n".join(chunk)}], max_tokens=40_000,
                       reasoning_effort="high", meta={"pass": "newtech", "window": f"closedbook-list-{b // CLOSED_BATCH}", "label": None})
        usage.append(_usage(r))
        for line in (r.content or "").splitlines():
            p = [x.strip() for x in line.strip().split("|")]
            if len(p) >= 2 and p[0] in ("KNOWN", "UNKNOWN") and p[1] in chunk:
                rows[p[1]] = {"said": p[0], "month": p[2] if p[0] == "KNOWN" and len(p) > 2 else None,
                              "what": p[3] if p[0] == "KNOWN" and len(p) > 3 else None}
    for name, r in rows.items():
        m, f = r["month"], first.get(name)
        r["first_hn"] = f
        r["month_ok"] = bool(m and f and re.fullmatch(r"\d{4}-\d{2}", m) and _month_gap(m, f[:7]) <= 1)
    obj = {"jev_answer": jev.content, "rows": rows, "asked": len(names), "answered": len(rows), "usage": usage,
           "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    OUT.mkdir(parents=True, exist_ok=True)
    _write_atomic(OUT / "closedbook.json", obj)
    return obj


CLOSED_SUBJECT = """From your own knowledge only (no documents are provided): what is {ask}? If you do not know, write UNKNOWN rather than guessing. At most 80 words."""


async def closedbook_subjects(http) -> dict:
    """The control for each deep dive: the same subject, asked with no HN text."""
    import asyncio

    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic

    async def one(sid):
        r = await chat(http, [{"role": "system", "content": CLOSED_SYSTEM},
                              {"role": "user", "content": CLOSED_SUBJECT.format(ask=SUBJECTS[sid]["ask"])}],
                       max_tokens=20_000, reasoning_effort="high", meta={"pass": "newtech", "window": f"closedbook-{sid}", "label": None})
        return sid, {"answer": (r.content or "").strip(), "usage": _usage(r)}

    res = dict(await asyncio.gather(*(one(sid) for sid in SUBJECTS if sid != "jev")))
    OUT.mkdir(parents=True, exist_ok=True)
    _write_atomic(OUT / "closedbook_subjects.json", res)
    return res


async def run_subjects(http, sids: list[str]) -> list[dict]:
    """All deep dives at once (their dossiers total < 5M est tokens, the in-flight limit)."""
    import asyncio

    total = sum(json.loads((DOSSIER / f"{s}.json").read_text())["est_tokens"] for s in sids)
    if total > 4_500_000:
        raise ValueError(f"{total} est tokens in flight; run fewer subjects at once")
    return await asyncio.gather(*(run(http, "high", s) for s in sids))


def write_report() -> str:
    """reports/new_to_the_model.md from site/data/newtech.json (run publish() first)."""
    nt = json.loads((ROOT / "site" / "data" / "newtech.json").read_text())
    subs = sorted(nt["subjects"], key=lambda s: -s["dossier"]["hit_items"])
    V = {"unknown": "said UNKNOWN", "wrong": "made up an answer", "vague": "vague guess", "knew": "knew it"}
    L = ["# New to the model: ten AI launches, worked out from Hacker News alone", "",
         "Generated by `hns.newtech.write_report()` from `site/data/newtech.json`.", "",
         "**Selection.** Jev first (Gio's pick). The other nine: from the discovery list (200 new AI things in 21 families, "
         "found from Jun–Dec 2026 headlines with no name list), the most-discussed item in each of the ten families whose top "
         "item is most discussed (HN items naming it since 2026-06, case-sensitive), skipping generic words. Where the item is "
         "one release of a line, the subject is the line.", "",
         "**Method.** For each: every HN thread in 2026 whose story mentions it (20+ points, full thread) and every other comment "
         "naming it, raw, in time order, capped at ~800K tokens (Jev: all 421K). One Savant call per subject; every line must cite ids. "
         "**Control:** the same model, asked about each with no documents and told to answer UNKNOWN unless it had specific knowledge.", "",
         "| Subject | Family | HN items read | Tokens in | Lines | Bad ids / cited | Spot-checked | Corrected | Closed book |",
         "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for s in subs:
        n = lambda c: sum(r["check"] == c for r in s["rows"])
        L.append(f"| {s['name']} | {s['family']} | {s['dossier']['items']:,} | {round(s['usage']['prompt_tokens'] / 1000)}K | {len(s['rows'])} | "
                 f"{s['bad_ids']} / {s['cited']} | {n('spot-checked')} | {n('corrected')} | {V.get(s['closed']['verdict'], '–')} |")
    cost = sum(s["usage"].get("list_cost") or 0 for s in subs)
    L += ["", f"Ten calls, {sum(s['usage']['prompt_tokens'] for s in subs) / 1e6:.1f}M tokens in, ${cost:.2f} at list price. "
          f"Closed-book questions: ${nt.get('closed_book', {}).get('cost', 0):.3f}.", "",
          "## What it worked out, and what it said with no documents", ""]
    for s in subs:
        what = next((r for r in s["rows"] if r["k"] == "WHAT"), None)
        who = next((r for r in s["rows"] if r["k"] == "WHO"), None)
        L += [f"### {s['name']}", "",
              f"- **From HN:** {what['f'][0] if what else '–'}" + (f" *({what['check']})*" if what and what["check"] else ""),
              f"- **Who:** {who['f'][0] if who else '–'}" + (f" *({who['check']})*" if who and who["check"] else ""),
              f"- **Family:** " + "; ".join(f"{r['f'][0]} ({r['f'][1] if len(r['f']) > 1 else ''})" for r in s["rows"] if r["k"] == "FAMILY"),
              f"- **No documents:** \"{(s['closed']['answer'] or '').strip()}\" → {V.get(s['closed']['verdict'], '–')}", ""]
    cb = nt.get("closed_book")
    if cb:
        L += ["## The discovery list, closed book", "",
              f"Asked about all {cb['asked']} discovered names with no documents, it answered UNKNOWN to {cb['unknown']}. "
              + "".join(f"It claimed {k['name']}, dating it {k['month']} (first big HN story in our window {k['first_hn'][:7]}), so that entry is probably not new. " for k in cb["known"]), ""]
    L += ["## Checks", "",
          "- Spot-checked lines: we read the cited stories and comments and they support the line. Line-level, not id-level: launch stories are cited by many lines.",
          "- Corrected: Jev's WHO (a person's name; an unrelated citation), Claude Cowork's WHO (an unrelated citation; an unsupported Windows claim), Gemini 4's WHO (Carbon's launch is 2026-10-28, not November).",
          "- Two Claude Fable 5 lines about export controls were dropped by the politics guard (count-only rule).",
          "- Unmarked lines haven't been checked by hand.", ""]
    text = "\n".join(L)
    (ROOT / "reports" / "new_to_the_model.md").write_text(text)
    return text

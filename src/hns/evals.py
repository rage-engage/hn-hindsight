"""Golden eval for the P1 tags (LONG_CONTEXT §4): a small synthetic window with known answers.

`hns eval p1` sends it through the real P1 prompt and schema and scores each case.
The ids are synthetic; the texts are written for the test, not taken from HN.
"""

from __future__ import annotations

import asyncio
import json

from hns.client import chat, new_http, window_messages
from hns.passes.p1_discover import WindowInfo, check_schema, validate_filter
from hns.prompts import p1 as prompt
from hns.schemas import p1 as schema

GOLDEN_WINDOW = """# Hacker News window eval | stories 2025-03-01 → 2025-03-01 | 4 stories, 11 comments
#S 900001 | 2025-03-01 | pts 412 | cmts 6 | rust-lang.org | Announcing Rust 1.90
#C 900011 ^900001 | Mark my words: in 5 years nobody will start a new C++ project, Rust will have replaced it for systems work.
#C 900012 ^900011 | That 2014 thread saying Rust was a fad aged badly. I remember people calling it a research toy.
#C 900013 ^900001 | Compile times are still painful on our 400k-line codebase. Incremental builds take 90 seconds.
#C 900014 ^900001 | This is cool.
#C 900015 ^900001 | As example_handle42 always says, charge more. Anyway, nice release.
#C 900016 ^900001 | I was wrong about async Rust. In 2019 I said it would never be usable; we now run all our services on Tokio.
#S 900002 | 2025-03-01 | pts 230 | cmts 2 | self | Ask HN: Which browser do you use in 2025?
#C 900021 ^900002 | I just wish Firefox would add proper vertical tab groups like Arc had.
#C 900022 ^900002 | Cancelled my Dropbox subscription after they capped the free plan at 3 devices. Never going back.
#S 900003 | 2025-03-01 | pts 180 | cmts 2 | example.gov | Senate votes on encryption backdoor bill
#C 900031 ^900003 | This bill will fail in the House, mark my words.
#C 900032 ^900003 | Signal says it will leave the country if this passes.
#S 900004 | 2025-03-01 | pts 95 | cmts 1 | iter.org | Fusion milestone at ITER
#C 900041 ^900004 | Commercial fusion power won't happen before 2050, whatever the press releases say.
"""

# (tag, cid, entity substring, allowed kinds/claims)
EXPECT = [
    ("predictions", 900011, "rust", {"will_replace", "will_succeed"}),
    ("predictions", 900041, "fusion", {"wont_happen", "timeline"}),
    ("retrospectives", 900012, "rust", {"aged_badly", "in_hindsight", "turned_out"}),
    ("retrospectives", 900016, "rust", {"i_was_wrong", "turned_out"}),
    ("complaints", 900013, "rust", {"complaint"}),
    ("complaints", 900021, "firefox", {"request"}),
    ("complaints", 900022, "dropbox", {"complaint"}),
]
ABSENT_CIDS = {900014, 900031, 900032}  # "This is cool." and the C1 thread
LABELS = {900001: {"A1", "A7"}, 900002: {"A9", "A6"}, 900003: {"C1"}, 900004: {"B9", "B1"}}


def _info() -> WindowInfo:
    import re

    root, cur = {}, None
    for m in re.finditer(r"^#([SC]) (\d+)", GOLDEN_WINDOW, re.M):
        i = int(m.group(2))
        if m.group(1) == "S":
            cur = i
        root[i] = cur
    stories = {i for i, r in root.items() if i == r}
    return WindowInfo("eval", "golden", "-", 600, stories, set(root), root, len(root) - len(stories), handles={"example_handle42"})


def score(raw: dict) -> dict:
    info = _info()
    errs = check_schema(raw, schema.SCHEMA)
    clean, rep = validate_filter(raw, info, GOLDEN_WINDOW)
    results = []
    for tag, cid, ent, kinds in EXPECT:
        key = "claim" if tag == "predictions" else "kind"
        hits = [x for x in clean[tag] if x["cid"] == cid]
        ok = any(ent in x["entity"].lower() and x[key] in kinds for x in hits)
        results.append({"case": f"{tag}:{cid}", "ok": ok, "got": [(x["entity"], x[key]) for x in hits]})
    sev = [x["sev"] for x in clean["complaints"] if x["cid"] == 900022]
    results.append({"case": "complaints:900022 sev=3", "ok": sev == [3], "got": sev})
    leaked = [x["cid"] for t in ("predictions", "retrospectives", "complaints") for x in clean[t] if x["cid"] in ABSENT_CIDS]
    results.append({"case": "no tags on 'This is cool.' or C1", "ok": not leaked, "got": leaked})
    raw_leak = [x["cid"] for t in ("predictions", "retrospectives", "complaints") for x in raw[t] if x["cid"] in {900031, 900032}]
    results.append({"case": "model itself skipped C1 (before code filter)", "ok": not raw_leak, "got": raw_leak})
    lab = {x["id"]: x["b"] for x in clean["labels"]}
    for sid, ok_b in LABELS.items():
        results.append({"case": f"label {sid}", "ok": lab.get(sid) in ok_b, "got": lab.get(sid)})
    text = json.dumps(clean)
    results.append({"case": "no username in output", "ok": "example_handle42" not in text, "got": rep.get("usernames_redacted", 0)})
    return {"schema_errors": errs[:5], "passed": sum(r["ok"] for r in results), "total": len(results), "cases": results}


async def run_p1_eval(effort: str = "low") -> dict:
    msgs = window_messages(GOLDEN_WINDOW, prompt.INSTRUCTIONS, prompt.WINDOW_SYSTEM)
    async with new_http() as http:
        r = await chat(http, msgs, max_tokens=40_000, reasoning_effort=effort, response_format=schema.RESPONSE_FORMAT,
                       meta={"pass": "eval", "label": f"p1_golden:{effort}", "schema_version": schema.SCHEMA_VERSION})
    out = score(json.loads(r.content))
    out["effort"] = effort
    out["usage"] = {"completion": r.completion_tokens, "reasoning": r.reasoning_tokens, "latency_s": round(r.latency_s, 1)}
    return out


def main(effort: str) -> dict:
    return asyncio.run(run_p1_eval(effort))


# ---------------------------------------------------------------- AI Ledger golden (AI_PULSE §4)

GOLDEN_AI_WINDOW = """# Hacker News AI selection eval | stories 2025-03-01 → 2025-03-01 | 2 threads, 7 comments
#S 910001 | 2025-03-01 | pts 900 | cmts 4 | openai.com | Introducing GPT-5
#C 910011 ^910001 | I think OpenAI really dropped the ball here I may go to Claude or something
#C 910012 ^910001 | Oh great, another 'revolutionary' model that can't count the r's in strawberry.
#C 910013 ^910001 | Cancelled my ChatGPT sub last month, Gemini does everything I need for half the hassle.
#C 910014 ^910013 | Nice weather in Lisbon today.
#S 910002 | 2025-03-01 | pts 300 | cmts 3 | self | Ask HN: What AI coding tools does your team use?
#C 910021 ^910002 | We're stuck on Azure OpenAI because of our enterprise agreement, but honestly Claude is way better for code.
#C 910022 ^910002 | Tried moving the team to Gemini, came crawling back to Claude after two weeks.
#C 910023 ^910002 | Everyone at my company uses Copilot but I find it useless.
"""


def score_ai(recs: dict[int, dict]) -> dict:
    def m(cid, p):
        return next((x for x in recs.get(cid, {}).get("m", []) if x["p"] == p), None)

    def sw(cid, a, b, st):
        return any(s["from"] == a and s["to"] == b and s["st"] == st for s in recs.get(cid, {}).get("sw", []))

    cases = [
        ("1 openai current, negative", (o := m(910011, "openai")) is not None and o["rel"] == "current" and o["sent"] < 0),
        ("1 anthropic considering, positive", (a := m(910011, "anthropic")) is not None and a["rel"] == "considering_using" and a["sent"] > 0),
        ("1 switch openai>anthropic considering", sw(910011, "openai", "anthropic", "considering")),
        ("2 lock-in contract", recs.get(910021, {}).get("lock") == "enterprise_contract"),
        ("2 anthropic positive", (a := m(910021, "anthropic")) is not None and a["sent"] > 0),
        ("3 openai former", (o := m(910013, "openai")) is not None and o["rel"] == "former"),
        ("3 google current", (g := m(910013, "google")) is not None and g["rel"] == "current"),
        ("3 switch openai>google completed", sw(910013, "openai", "google", "completed")),
        ("4 sarcasm: openai negative", (o := m(910012, "openai")) is not None and o["sent"] < 0),
        ("5 switch anthropic>google reverted", sw(910022, "anthropic", "google", "reverted")),
        ("5 anthropic current", (a := m(910022, "anthropic")) is not None and a["rel"] == "current"),
        ("6 microsoft current, negative", (x := m(910023, "microsoft")) is not None and x["rel"] == "current" and x["sent"] < 0),
        ("no line for the off-topic comment", 910014 not in recs),
    ]
    return {"passed": sum(ok for _, ok in cases), "total": len(cases), "cases": [{"case": c, "ok": ok} for c, ok in cases]}


async def run_ai_eval(effort: str = "low") -> dict:
    import re

    from hns.prompts import ai as aiprompt
    from hns.schemas import ai as aischema

    ids = {int(x) for x in re.findall(r"^#C (\d+)", GOLDEN_AI_WINDOW, re.M)}
    msgs = window_messages(GOLDEN_AI_WINDOW, aiprompt.INSTRUCTIONS, aiprompt.WINDOW_SYSTEM)
    async with new_http() as http:
        r = await chat(http, msgs, max_tokens=30_000, reasoning_effort=effort,
                       meta={"pass": "eval", "label": f"ai_golden:{effort}", "schema_version": aischema.SCHEMA_VERSION})
    recs, rep = aischema.parse(r.content, ids)
    out = score_ai(recs)
    out |= {"effort": effort, "raw": r.content, "parse": rep,
            "usage": {"completion": r.completion_tokens, "reasoning": r.reasoning_tokens, "latency_s": round(r.latency_s, 1)}}
    return out


def main_ai(effort: str) -> dict:
    return asyncio.run(run_ai_eval(effort))

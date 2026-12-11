"""P2 Judge: the whole history of HN in one context, raw (SPEC §5.3, LONG_CONTEXT §6).

Input: every live story with score >= T from 2006 to today, one line each:
`id | date | points | comments | domain | title`, in time order. No summaries.
Output: runs/judge/<run>.json (catalog): eras, canonical entities with aliases and
disambiguation, races, hypotheses, and the L1-L3 subjects. Politics and people are
dropped in code after the call.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from hns import guards
from hns.clean import clean_title, domain
from hns.client import chat, new_http
from hns.config import DATA, RUNS
from hns.pack import TOKENS_PER_REAL, _con, _src, enc, source_files
from hns.passes.p1_discover import _write_atomic, check_schema
from hns.prompts.p1 import WINDOW_SYSTEM

OUT = RUNS / "judge"
INPUT_DIR = DATA / "judge"
SCHEMA_VERSION = "judge.v1"

KINDS = ["language", "framework", "library", "database", "company", "product", "platform", "crypto_asset", "ai_model",
         "hardware", "concept", "other", "person", "political"]
METRICS = ["cumulative_mentions", "share_of_voice", "per_10k_comments", "net_sentiment"]
GRAN = ["day", "week", "month", "quarter", "year"]


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_S = {"type": "string"}
_SA = {"type": "array", "items": _S}
_IA = {"type": "array", "items": {"type": "integer"}}

SCHEMA = _obj({
    "eras": {"type": "array", "items": _obj({"name": _S, "start": _S, "end": _S, "description": _S})},
    "entities": {"type": "array", "items": _obj({
        "id": _S, "name": _S, "kind": {"type": "string", "enum": KINDS},
        "aliases": _SA, "case_sensitive_aliases": _SA, "exclude_phrases": _SA, "disambiguation": _S})},
    "races": {"type": "array", "items": _obj({
        "race_id": _S, "title": _S, "question": _S, "entrants": _SA,
        "metric": {"type": "string", "enum": METRICS},
        "time_scales": {"type": "array", "items": _obj({"name": _S, "start": _S, "end": _S,
                                                         "granularity": {"type": "string", "enum": GRAN}, "rationale": _S})},
        "entry_rule": _S, "pacing_hints": _SA, "why_interesting": _S, "expected_surprises": _SA,
        "evidence_ids": _IA})},
    "hypotheses": {"type": "array", "items": _obj({"id": _S, "claim": _S, "evidence_ids": _IA})},
    "subjects": {"type": "array", "items": _obj({
        "subject_id": _S, "name": _S, "entity_ids": _SA, "tasks": {"type": "array", "items": {"type": "string", "enum": ["L1", "L2", "L3"]}},
        "sub_questions": _SA, "why": _S})},
})
RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "judge_catalog", "strict": True, "schema": SCHEMA}}

_HEAD = """The message above is the complete history of Hacker News front-page-level stories: every story with {min_score}+ points from October 2006 to {last_date}, one per line:
id | date | points | comments | domain | title

You are the Judge. Read the whole history and produce part of a catalog that later passes will use. Everything you name must be grounded in the list above.
"""

_RULES = """
Rules:
- Nothing political: no politicians, parties, governments, regulation, elections or tech policy anywhere in the output.
- No usernames and no individual people.
- Every id you cite must be copied exactly from the list.
- Output one JSON object only, no prose, no code fences."""

INSTR_A = _HEAD + """
Return {{"eras": [...], "entities": [...]}}:

1. eras: 8-15 sections of HN history in your own words. Fields: name, start (YYYY-MM), end (YYYY-MM), description (one line).

2. entities: 150-300 canonical, NON-political things HN discussed over the years: languages, frameworks, libraries, databases, companies, products, platforms, crypto assets, AI models, hardware, concepts.
   Fields: id (short lowercase slug), name, kind (language | framework | library | database | company | product | platform | crypto_asset | ai_model | hardware | concept | other),
   aliases (lowercase literal phrases that mean this entity in HN text: spellings, abbreviations, product names; used for case-insensitive keyword search, so avoid ambiguous common words),
   case_sensitive_aliases (aliases only safe with their capitalization: "Go", "Rust", "Swift", "Apple"),
   exclude_phrases (lowercase phrases that signal the OTHER meaning: "go to", "rust belt", "taylor swift"),
   disambiguation (one sentence: "Go = the programming language; ignore the verb").
   Skip people and anything political entirely.""" + _RULES

INSTR_B = _HEAD + """
The message after the story list is the canonical entity table you already built, with DETERMINISTIC counts computed by a keyword scan over every HN comment: how many comments mentioned each entity in each year, and that number per 10k comments.
Use the story list for context and evidence, and the count table for the numbers. Races and hypotheses are candidates: later passes compute the exact series and verify each hypothesis, so propose what the data suggests and say what should be checked.
Return {{"races": [...], "hypotheses": [...], "subjects": [...]}}:

1. races: 20-40 candidate "bar chart races" between comparable entrants, each answering a question HN cares about.
   Fields: race_id (slug), title, question, entrants (entity ids from the table), metric (cumulative_mentions | share_of_voice | per_10k_comments | net_sentiment),
   time_scales (list of {{name, start, end, granularity: day|week|month|quarter|year, rationale}}; at least an all-time view plus your zoomed views: eras, specific years, specific weeks),
   entry_rule (when entrants appear), pacing_hints (periods to slow down for, stretches to speed through), why_interesting, expected_surprises (list),
   evidence_ids (up to 5 story ids from the list).

2. hypotheses: 15-30 surprising, checkable claims about HN's history ("X overtook Y in attention in 2016, two years before the mainstream").
   Fields: id (h01, h02, ...), claim, evidence_ids (up to 5 story ids).

3. subjects: 40-80 subjects for long-context deep dives, each a topic HN discussed for many years (nothing political, nothing about individual people).
   Fields: subject_id (slug), name, entity_ids (from the table: ONLY the entities whose mentions should be pulled into this subject's dossier; usually one, several only when the subject is itself a comparison such as an editor war), tasks (any of "L1": HN made checkable predictions about it; "L2": long-running complaints or feature requests; "L3": HN's consensus about it changed over time),
   sub_questions (for large subjects, 2-4 narrower questions like "rust: compile times"; else empty), why (one sentence).""" + _RULES


def _parse_json(text: str | None) -> dict | None:
    if not text:
        return None
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(text[a:b + 1])
    except json.JSONDecodeError:
        return None


SCHEMA_A = _obj({k: SCHEMA["properties"][k] for k in ("eras", "entities")})
SCHEMA_B = _obj({k: SCHEMA["properties"][k] for k in ("races", "hypotheses", "subjects")})


def build_input(min_score: int = 200) -> Path:
    INPUT_DIR.mkdir(parents=True, exist_ok=True)
    con = _con()
    rows = con.execute(
        f"""SELECT id, time, score, descendants, url, title FROM {_src(source_files())}
            WHERE type = 1 AND deleted = 0 AND dead = 0 AND score >= {min_score} AND title <> '' ORDER BY time, id"""
    ).fetchall()
    lines = [f"{i} | {t:%Y-%m-%d} | {s} | {d} | {domain(u) or 'self'} | {clean_title(ti)}" for i, t, s, d, u, ti in rows]
    text = "Hacker News stories with " + str(min_score) + "+ points, 2006 → " + f"{rows[-1][1]:%Y-%m-%d}" + \
        "\nid | date | points | comments | domain | title\n" + "\n".join(lines) + "\n"
    path = INPUT_DIR / f"stories_ge{min_score}.txt"
    path.write_text(text)
    meta = {"min_score": min_score, "stories": len(rows), "last_date": f"{rows[-1][1]:%Y-%m-%d}",
            "est_tokens": len(enc().encode_ordinary(text)), "ids": None}
    (INPUT_DIR / f"stories_ge{min_score}.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps(meta, indent=1))
    return path


def _ints(xs) -> list[int]:
    out = []
    for x in xs if isinstance(xs, list) else [xs]:
        if isinstance(x, int):
            out.append(x)
        elif isinstance(x, str):
            out += [int(m) for m in __import__("re").findall(r"\d{2,}", x)]
    return out


def _strs(xs) -> list[str]:
    if isinstance(xs, list):
        return [str(x) for x in xs]
    return [xs] if isinstance(xs, str) and xs else []


def _coerce(cat: dict) -> dict:
    """Free JSON (no strict schema) sometimes has ids as strings or a list field as one string."""
    for r in cat.get("races", []):
        r["evidence_ids"] = _ints(r.get("evidence_ids", []))
        for f in ("pacing_hints", "expected_surprises", "entrants"):
            r[f] = _strs(r.get(f, []))
    for h in cat.get("hypotheses", []):
        h["evidence_ids"] = _ints(h.get("evidence_ids", []))
    for s_ in cat.get("subjects", []):
        for f in ("entity_ids", "tasks", "sub_questions"):
            s_[f] = _strs(s_.get(f, []))
    for e in cat.get("entities", []):
        for f in ("aliases", "case_sensitive_aliases", "exclude_phrases"):
            e[f] = _strs(e.get(f, []))
    return cat


def _filter(cat: dict, story_ids: set[int]) -> tuple[dict, dict]:
    rep: dict = {}
    cat = _coerce(cat)

    def bump(k):
        rep[k] = rep.get(k, 0) + 1

    ents = []
    for e in cat["entities"]:
        if e["kind"] in ("person", "political") or guards.is_political(e["name"], *e["aliases"], e["disambiguation"]):
            bump("entities_dropped")
            continue
        ents.append(e)
    keep = {e["id"] for e in ents}
    races = []
    for r in cat["races"]:
        r["entrants"] = [x for x in r["entrants"] if x in keep]
        r["evidence_ids"] = [i for i in r["evidence_ids"] if i in story_ids]
        if len(r["entrants"]) < 2 or guards.is_political(r["title"], r["question"], r["why_interesting"]):
            bump("races_dropped")
            continue
        races.append(r)
    hyps = []
    for h in cat["hypotheses"]:
        bad = [i for i in h["evidence_ids"] if i not in story_ids]
        rep["hypothesis_bad_ids"] = rep.get("hypothesis_bad_ids", 0) + len(bad)
        h["evidence_ids"] = [i for i in h["evidence_ids"] if i in story_ids]
        if guards.is_political(h["claim"]):
            bump("hypotheses_dropped")
            continue
        hyps.append(h)
    subs = []
    for s in cat["subjects"]:
        s["entity_ids"] = [x for x in s["entity_ids"] if x in keep]
        if guards.is_political(s["name"], s["why"], *s["sub_questions"]):
            bump("subjects_dropped")
            continue
        subs.append(s)
    eras = [e for e in cat["eras"] if not guards.is_political(e["name"], e["description"]) or bump("eras_dropped")]
    return {"eras": eras, "entities": ents, "races": races, "hypotheses": hyps, "subjects": subs}, rep


async def run(min_score: int = 200, effort: str = "high", tag: str = "v1", run_id: int = 1, mentions_name: str | None = None) -> Path:
    """Two calls on the same cached story list: (A) eras + entities, then (B) races, hypotheses, subjects.

    No strict response_format: in schema mode the reasoning is not streamed, and a request that
    stays silent ~30 min is cut by the server (measured 2026-12-11). JSON is validated in code.
    """
    import re

    path = INPUT_DIR / f"stories_ge{min_score}.txt"
    meta = json.loads((INPUT_DIR / f"stories_ge{min_score}.json").read_text())
    text = path.read_text()
    story_ids = {int(x) for x in re.findall(r"^(\d+) \|", text, re.M)}
    fmt = {"min_score": min_score, "last_date": meta["last_date"]}
    base = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text}]
    est = int(meta["est_tokens"] / TOKENS_PER_REAL)
    OUT.mkdir(parents=True, exist_ok=True)
    stem = f"{tag}_ge{min_score}_run{run_id}"
    usage = []

    async def call(http, msgs, label):
        t0 = time.monotonic()
        r = await chat(http, msgs, max_tokens=200_000, reasoning_effort=effort, cache_key=f"judge:ge{min_score}",
                       est_prompt_tokens=est, max_attempts=2,
                       meta={"pass": "judge", "label": f"{stem}:{label}", "schema_version": SCHEMA_VERSION})
        usage.append({"stage": label, "prompt_tokens": r.prompt_tokens, "cached_tokens": r.cached_tokens,
                      "completion_tokens": r.completion_tokens, "reasoning_tokens": r.reasoning_tokens,
                      "latency_s": round(r.latency_s), "finish_reason": r.finish_reason})
        (OUT / "raw").mkdir(parents=True, exist_ok=True)
        (OUT / "raw" / f"{stem}_{label}.txt").write_text(r.content or "")
        print(f"judge {stem} {label}: {round(time.monotonic() - t0)}s, out {r.completion_tokens} "
              f"(reason {r.reasoning_tokens}), cached {r.cached_tokens}, finish {r.finish_reason}", flush=True)
        return _parse_json(r.content)

    async with new_http(timeout_s=3600) as http:
        saved_a = OUT / "raw" / f"{stem}_A.txt"
        a = _parse_json(saved_a.read_text()) if saved_a.exists() else None
        if a is not None:
            print(f"judge {stem} A: reusing {saved_a}", flush=True)
        else:
            a = await call(http, base + [{"role": "user", "content": INSTR_A.format(**fmt)}], "A")
        if a is None:
            raise RuntimeError("judge stage A: no JSON")
        errs = check_schema(a, SCHEMA_A)
        from hns.dossier import MENTIONS, mentions, yearly_table

        ents = [e for e in _coerce({"entities": a.get("entities", [])})["entities"] if e.get("id")]
        mentions_name = mentions_name or stem
        if not (MENTIONS / mentions_name).exists():  # keyword pass for this run's own entities (~4 min)
            ent_file = OUT / f"{stem}_entities.json"
            _write_atomic(ent_file, {"entities": ents, "subjects": []})
            mentions(ent_file, "2006-10", "2026-12", workers=8, name=mentions_name)
        table = yearly_table(mentions_name, ents)
        b = await call(http, base + [{"role": "user", "content": table}, {"role": "user", "content": INSTR_B.format(**fmt)}], "B")
        if b is None:
            raise RuntimeError("judge stage B: no JSON")
        errs += check_schema(b, SCHEMA_B)

    raw = {**a, **b}
    for k in ("eras", "entities", "races", "hypotheses", "subjects"):
        raw.setdefault(k, [])
    for e in raw["entities"]:  # tolerate missing optional lists in free JSON
        for f in ("aliases", "case_sensitive_aliases", "exclude_phrases"):
            e.setdefault(f, [])
        e.setdefault("disambiguation", "")
        e.setdefault("kind", "other")
    for r_ in raw["races"]:
        for f in ("entrants", "evidence_ids", "pacing_hints", "expected_surprises", "time_scales"):
            r_.setdefault(f, [])
        for f in ("title", "question", "why_interesting", "entry_rule"):
            r_.setdefault(f, "")
    for h in raw["hypotheses"]:
        h.setdefault("evidence_ids", [])
        h.setdefault("claim", "")
    for s_ in raw["subjects"]:
        for f in ("entity_ids", "tasks", "sub_questions"):
            s_.setdefault(f, [])
        s_.setdefault("why", "")
        s_.setdefault("name", s_.get("subject_id", ""))
    errs = check_schema(_coerce(raw), SCHEMA)  # report what is still wrong after coercion
    cat, rep = _filter(raw, story_ids)
    p = OUT / f"{stem}.json"
    _write_atomic(p, {"schema_version": SCHEMA_VERSION, "min_score": min_score, "last_date": meta["last_date"], "effort": effort,
                      "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "usage": usage,
                      "schema_errors": errs[:20], "filtered": rep, **cat})
    print(f"judge {stem}: {len(cat['entities'])} entities, {len(cat['races'])} races, {len(cat['hypotheses'])} hypotheses, "
          f"{len(cat['subjects'])} subjects, {len(cat['eras'])} eras, filtered {rep}, schema errors {len(errs)} -> {p}", flush=True)
    return p


def rebuild(stem: str, min_score: int = 200) -> Path:
    """Re-parse and re-filter a run from its saved raw A/B outputs (no API call)."""
    import re

    text = (INPUT_DIR / f"stories_ge{min_score}.txt").read_text()
    story_ids = {int(x) for x in re.findall(r"^(\d+) \|", text, re.M)}
    a = _parse_json((OUT / "raw" / f"{stem}_A.txt").read_text())
    b = _parse_json((OUT / "raw" / f"{stem}_B.txt").read_text())
    p = OUT / f"{stem}.json"
    old = json.loads(p.read_text()) if p.exists() else {}
    raw = _coerce({**a, **b})
    errs = check_schema(raw, SCHEMA)
    cat, rep = _filter(raw, story_ids)
    _write_atomic(p, {**{k: v for k, v in old.items() if k not in cat}, "schema_errors": errs[:20], "filtered": rep, **cat})
    print(f"rebuilt {p}: {len(cat['races'])} races, {len(cat['hypotheses'])} hypotheses, {len(cat['subjects'])} subjects, "
          f"filtered {rep}, schema errors {len(errs)}")
    return p

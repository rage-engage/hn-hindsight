"""L1-L3 long-context tasks: one context per subject holding its full history (LONG_CONTEXT §5).

Dossiers are built deterministically (keyword mentions from the Judge's aliases + cue
patterns), raw, in time order. No summaries. Each selected comment appears with its
thread title and a parent snippet:

    #T <story id> | YYYY-MM-DD | pts N | <title>
    #P <parent id> | <parent text, first 300 chars>
    #C <id> ^<parent id> | YYYY-MM-DD | <text>

Outputs are compact text lines (output tokens are the scarce resource, reports/pilot_p1.md).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from hns.config import DATA, RUNS
from hns.dossier import ITEMS, MENTIONS
from hns.pack import TOKENS_PER_REAL, _con, enc

DOSSIERS = DATA / "dossiers"
OUT = RUNS / "longctx"
BUDGET_EST = int(3_300_000 * TOKENS_PER_REAL)  # est tokens, leaves room for instructions + output under 4M
PARENT_CHARS = 300

# Cue patterns (lowercase text). High recall on purpose: Savant decides what really counts.
CUES = {
    "prediction": r"\b(will (replace|kill|die|win|dominate|take over|never|eventually|overtake|fail|succeed|become|be dead|be gone|be the|be obsolete|disappear|go away|catch on|take off|be irrelevant)|won'?t (last|survive|catch on|take off|happen|replace|matter|go anywhere)|in (\d+|a few|five|ten|two|three|twenty) (years|decades)|by 20\d\d|mark my words|i predict|my prediction|prediction:|i bet|bet you|(is|are) the future|(is|are) dying|(is|are) dead|next big thing|in the next (few|\d+|five|ten) years|within (a|the next|\d+|a few) (year|years|decade)|give it (a few|\d+|five|ten|two) years|(is|are) doomed|(is|are) going to (replace|kill|die|win|dominate|take over|fail|be))",
    "retrospective": r"\b(aged (well|badly|poorly|like)|turned out|in hindsight|i was wrong|i was right|we were wrong|remember when|back in (19|20)\d\d|(\d+|few|ten|five) years ago|people (said|were saying|predicted)|everyone (said|was saying|predicted)|predicted that|called it|looking back|in retrospect|didn'?t age well|time has shown|history has shown)",
    "complaint": r"\b(still (no|doesn'?t|can'?t|hasn'?t|lacks|missing|broken|not|isn'?t|won'?t)|i wish|please add|why (can'?t|doesn'?t|isn'?t|won'?t)|annoying|frustrat\w*|is broken|are broken|terrible|the worst|pain point|deal ?breaker|gave up on|switched away|missing feature|feature request|so slow|too slow|bloated|unusable|nightmare|hate (that|how|the)|biggest (problem|issue|complaint)|my (main|biggest|only) (gripe|complaint|issue)|regression)",
}


def _q(s: str) -> str:
    return s.replace("'", "''")


def _render(rows: list[tuple], titles: dict[int, tuple]) -> tuple[str, int]:
    """rows: (id, parent, root, time, text, ptext, pkind) in time order."""
    out, seen_t, seen_p = [], set(), set()
    for i, parent, root, t, text, ptext, pkind in rows:
        if root not in seen_t and root in titles:
            st, pts, title = titles[root]
            out.append(f"#T {root} | {st:%Y-%m-%d} | pts {pts} | {title}")
            seen_t.add(root)
        if pkind == "C" and parent not in seen_p and ptext:
            out.append(f"#P {parent} | {ptext[:PARENT_CHARS].replace(chr(10), ' ')}")
            seen_p.add(parent)
        out.append(f"#C {i} ^{parent} | {t:%Y-%m-%d} | {text}")
    text = "\n".join(out) + "\n"
    return text, len(enc().encode_ordinary(text))


def _titles(con, roots: list[int]) -> dict[int, tuple]:
    if not roots:
        return {}
    import pyarrow as pa

    con.register("_roots", pa.table({"id": roots}))
    rows = con.execute(
        f"""SELECT i.id, i.time, i.text FROM read_parquet('{ITEMS}/*.parquet') i JOIN _roots USING (id) WHERE i.kind = 'S'"""
    ).fetchall()
    out = {}
    for i, t, text in rows:
        head = text.split("\n", 1)[0]  # "#S id | date | pts N | cmts N | domain | title"
        parts = head.split(" | ", 5)
        pts = parts[2].replace("pts ", "") if len(parts) > 2 else "?"
        out[i] = (t, pts, parts[5] if len(parts) > 5 else head)
    return out


def select(con, catalog: str, entity_ids: list[str], cue: str | None, limit_est: int, order: str = "time") -> tuple[str, dict]:
    ents = ", ".join(f"'{_q(e)}'" for e in entity_ids)
    cue_sql = f"AND regexp_matches(lower(i.text), '{_q(CUES[cue])}')" if cue else ""
    rows = con.execute(
        f"""WITH m AS (SELECT DISTINCT id FROM read_parquet('{MENTIONS / catalog}/*.parquet') WHERE entity IN ({ents}))
            SELECT i.id, i.parent, i.root, i.time, i.text
            FROM read_parquet('{ITEMS}/*.parquet') i JOIN m USING (id)
            WHERE i.kind = 'C' {cue_sql}
            ORDER BY i.time, i.id"""
    ).fetchall()
    return _finish(con, rows, limit_est)


def _finish(con, rows: list[tuple], limit_est: int) -> tuple[str, dict]:
    import pyarrow as pa

    parents = sorted({r[1] for r in rows if r[1]})
    pmap: dict[int, tuple] = {}
    if parents:
        con.register("_parents", pa.table({"id": parents}))
        for i, kind, text in con.execute(
            f"SELECT i.id, i.kind, i.text FROM read_parquet('{ITEMS}/*.parquet') i JOIN _parents USING (id)"
        ).fetchall():
            pmap[i] = (kind, text)
    titles = _titles(con, sorted({r[2] for r in rows}))
    full = [(i, p, root, t, text, (pmap.get(p) or (None, None))[1], (pmap.get(p) or (None, None))[0]) for i, p, root, t, text in rows]
    text, n = _render(full, titles)
    dropped = 0
    if n > limit_est:  # too big: keep an even spread over time (deterministic thinning, never summarizing)
        f, keep = limit_est / n * 0.97, full
        while n > limit_est and f > 0.005:
            k = max(1, int(len(full) * f))
            keep = [full[j] for j in sorted({int(x * len(full) / k) for x in range(k)})]
            text, n = _render(keep, titles)
            f *= 0.93
        dropped = len(full) - len(keep)
    return text, {"comments": len(rows), "dropped_to_fit": dropped, "est_tokens": n}


def yearly_counts(con, catalog: str, entity_ids: list[str]) -> str:
    ents = ", ".join(f"'{_q(e)}'" for e in entity_ids)
    rows = con.execute(
        f"""WITH m AS (SELECT DISTINCT id FROM read_parquet('{MENTIONS / catalog}/*.parquet') WHERE entity IN ({ents})),
                 tot AS (SELECT year(time) y, count(*) n FROM read_parquet('{ITEMS}/*.parquet') WHERE kind = 'C' GROUP BY 1)
            SELECT year(i.time) y, count(*) c, any_value(tot.n) FROM read_parquet('{ITEMS}/*.parquet') i JOIN m USING (id)
            JOIN tot ON tot.y = year(i.time) WHERE i.kind = 'C' GROUP BY 1 ORDER BY 1"""
    ).fetchall()
    lines = ["year | comments mentioning the subject | per 10k HN comments"]
    lines += [f"{y} | {c} | {c / n * 1e4:.1f}" for y, c, n in rows]
    return "\n".join(lines)


def top_threads(con, catalog: str, entity_ids: list[str], per_period: int, period: str, limit_est: int) -> tuple[str, dict]:
    """L3 / L1 outcome evidence: subject comments from the top-engagement subject threads of each period."""
    ents = ", ".join(f"'{_q(e)}'" for e in entity_ids)
    trunc = {"quarter": "quarter", "year": "year"}[period]
    rows = con.execute(
        f"""WITH m AS (SELECT DISTINCT id FROM read_parquet('{MENTIONS / catalog}/*.parquet') WHERE entity IN ({ents})),
                 s AS (SELECT i.id root, i.time, CAST(regexp_extract(i.text, 'cmts (\\d+)', 1) AS INT) cmts
                       FROM read_parquet('{ITEMS}/*.parquet') i JOIN m USING (id) WHERE i.kind = 'S'),
                 r AS (SELECT root FROM (SELECT root, row_number() OVER (PARTITION BY date_trunc('{trunc}', time) ORDER BY cmts DESC, root) k FROM s) WHERE k <= {per_period})
            SELECT i.id, i.parent, i.root, i.time, i.text FROM read_parquet('{ITEMS}/*.parquet') i
            JOIN r USING (root) JOIN m USING (id) WHERE i.kind = 'C' ORDER BY i.time, i.id"""
    ).fetchall()
    return _finish(con, rows, limit_est)


def build(catalog_path: Path, subject: dict, task: str, catalog_name: str) -> tuple[Path, dict]:
    cat = json.loads(Path(catalog_path).read_text())
    ents = {e["id"]: e for e in cat["entities"]}
    eids = [e for e in subject["entity_ids"] if e in ents]
    con = _con()
    parts, meta = [], {"subject": subject["subject_id"], "task": task, "entities": eids}
    header = (f"# Subject: {subject['name']} — entities: "
              + "; ".join(f"{ents[e]['name']} ({ents[e]['disambiguation']})" for e in eids))
    if task == "L1":
        pred, m1 = select(con, catalog_name, eids, "prediction", int(BUDGET_EST * 0.45))
        retro, m2 = select(con, catalog_name, eids, "retrospective", int(BUDGET_EST * 0.2))
        outc, m3 = top_threads(con, catalog_name, eids, 2, "year", BUDGET_EST - m1["est_tokens"] - m2["est_tokens"] - 20_000)
        parts = [header, "## A. Comments that may contain predictions (time order)", pred,
                 "## B. Comments that may look back at earlier claims (time order)", retro,
                 "## C. Outcome evidence: the subject's comments in its two most-discussed threads of every year", outc]
        meta |= {"predictions": m1, "retrospectives": m2, "outcomes": m3}
    elif task == "L2":
        compl, m1 = select(con, catalog_name, eids, "complaint", BUDGET_EST - 30_000)
        parts = [header, "## Yearly mention counts (deterministic)", yearly_counts(con, catalog_name, eids),
                 "## Comments that may contain complaints or requests (time order)", compl]
        meta |= {"complaints": m1}
    elif task == "L3":
        top, m1 = top_threads(con, catalog_name, eids, 3, "quarter", BUDGET_EST - 30_000)
        parts = [header, "## Yearly mention counts (deterministic)", yearly_counts(con, catalog_name, eids),
                 "## The subject's comments in its three most-discussed threads of every quarter (time order)", top]
        meta |= {"top_threads": m1}
    text = "\n\n".join(parts) + "\n"
    out = DOSSIERS / catalog_name / task / f"{subject['subject_id']}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    meta["est_tokens"] = len(enc().encode_ordinary(text))
    meta["built_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1))
    return out, meta


# ---------------------------------------------------------------- prompts + parsers

L1_INSTRUCTIONS = """The message above is the complete Hacker News history of one subject, raw, in time order:
- section A: comments that may contain predictions about it,
- section B: comments that may look back at earlier claims,
- section C: what HN said about it in its most-discussed threads of every later year (outcome evidence).
Lines: #T = thread title, #P = parent comment snippet, #C <id> ^<parent> | <date> | <text>.

Task: find the real, checkable predictions about the subject in section A (at most 150; prefer specific, consequential ones), and judge each against what HN itself later said.
Write one line per prediction, oldest first:
<comment id> | <verdict> | <outcome evidence ids> | <retrospective ids> | <claim in at most 15 words>
verdict: came_true | came_false | partly | unresolved | unclear | model_knowledge
- outcome evidence ids: comment ids (#C) from this context, dated AFTER the prediction, that show how it turned out. Separate with spaces.
- If you can only judge it from your own knowledge and nothing in this context shows the outcome, use model_knowledge and leave the evidence empty.
- retrospective ids: comments in section B that look back at this specific prediction or claim, else empty.
Then one final line:
CONSENSUS | <at most 40 words: how accurate HN's predictions about this subject were overall, and in which era it was most wrong>
No usernames. Plain text only."""

L2_INSTRUCTIONS = """The message above is the complete Hacker News history of complaints and requests about one subject, raw, in time order, after a table of yearly mention counts.
Lines: #T = thread title, #P = parent comment snippet, #C <id> ^<parent> | <date> | <text>.

Task: merge the complaints and feature requests into canonical issues (at most 40, the most persistent first).
Write one line per issue:
<issue slug> | <first seen YYYY-MM> | <last seen YYYY-MM> | <status> | <evidence ids> | <at most 15 words describing the issue>
status: still_open (raised within the last 12 months of this history) | fixed (it stopped AND a comment says it was fixed; include that comment id) | faded (stopped, with no evidence it was fixed) | recurring (went quiet, then came back)
evidence ids: 3-8 comment ids spanning the issue's lifetime (earliest, latest, and the fix if any).
Then one final line:
LONGEST | <the issue slugs of the 3 longest-running unresolved issues>
No usernames. Plain text only."""

L3_INSTRUCTIONS = """The message above is what Hacker News said about one subject in its three most-discussed threads of every quarter, raw, in time order, after a table of yearly mention counts.
Lines: #T = thread title, #P = parent comment snippet, #C <id> ^<parent> | <date> | <text>.

Task: identify the phases of HN's consensus about the subject and the reversal points.
Write one line per phase, in order:
PHASE | <start YYYY-MM> | <end YYYY-MM> | <stance: enthusiastic|positive|mixed|skeptical|negative|dismissive> | <evidence ids> | <at most 20 words on the dominant view>
Then one line per reversal between phases:
FLIP | <YYYY-MM> | <from stance> > <to stance> | <trigger: thread or comment ids> | <at most 25 words: what changed and which arguments moved>
Use 3-8 evidence ids per line, all from this context. No usernames. Plain text only."""

INSTRUCTIONS = {"L1": L1_INSTRUCTIONS, "L2": L2_INSTRUCTIONS, "L3": L3_INSTRUCTIONS}
_IDS = re.compile(r"\d{3,}")


def parse(task: str, text: str, ids: set[int]) -> tuple[list[dict], dict]:
    rows, rep = [], {"lines": 0, "bad_ids": 0}
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2 or (len(parts) < 3 and parts[0] not in ("CONSENSUS", "LONGEST")):
            continue
        rep["lines"] += 1

        def idl(s):
            got = [int(x) for x in _IDS.findall(s)]
            rep["bad_ids"] += sum(1 for x in got if x not in ids)
            return [x for x in got if x in ids]

        head = re.sub(r"^#?[CP]?\s*", "", parts[0])
        if task == "L1" and head.isdigit() and len(parts) >= 5:
            cid = int(head)
            if cid not in ids:
                rep["bad_ids"] += 1
                continue
            v = parts[1]
            ev_all = idl(parts[2])
            ev = [x for x in ev_all if x > cid]  # HN ids grow with time: outcome evidence must come later
            rep["evidence_not_later"] = rep.get("evidence_not_later", 0) + len(ev_all) - len(ev)
            if v in ("came_true", "came_false", "partly") and not ev:
                v = "model_knowledge"  # integrity rule: no in-context evidence, no headline stat
            rows.append({"cid": cid, "verdict": v, "evidence": ev, "retros": idl(parts[3]), "claim": parts[4]})
        elif task == "L1" and parts[0] == "CONSENSUS":
            rows.append({"consensus": parts[1]})
        elif task == "L2" and len(parts) >= 6 and parts[0] != "LONGEST":
            rows.append({"issue": parts[0], "first": parts[1], "last": parts[2], "status": parts[3],
                         "evidence": idl(parts[4]), "desc": parts[5]})
        elif task == "L2" and parts[0] == "LONGEST":
            rows.append({"longest": [x.strip() for x in parts[1].split(",")]})
        elif task == "L3" and parts[0] == "PHASE" and len(parts) >= 6:
            rows.append({"phase": True, "start": parts[1], "end": parts[2], "stance": parts[3], "evidence": idl(parts[4]), "view": parts[5]})
        elif task == "L3" and parts[0] == "FLIP" and len(parts) >= 5:
            rows.append({"flip": True, "when": parts[1], "change": parts[2], "trigger": idl(parts[3]), "what": parts[4]})
    return rows, rep


BAD_ID_MAX = 0.10       # share of cited ids that aren't in the dossier
MIN_REASONING = 1_000   # reasoning tokens expected from a call over more than 200K tokens of input


def suspect(obj: dict) -> str | None:
    """Why a saved L1-L3 output looks degraded, or None. Applied to every new output, and to old ones by hand."""
    u, rep = obj.get("usage") or {}, obj["parse"]
    cited = rep["bad_ids"] + sum(len(r.get("evidence", [])) + len(r.get("retros", [])) + len(r.get("trigger", []))
                                 + (1 if "cid" in r else 0) for r in obj["rows"])
    if cited and rep["bad_ids"] / cited > BAD_ID_MAX:
        return f"{rep['bad_ids']} of {cited} cited ids are not in the dossier"
    if (u.get("reasoning_tokens") or 0) < MIN_REASONING and (u.get("prompt_tokens") or 0) > 200_000:
        return f"only {u.get('reasoning_tokens')} reasoning tokens for {u.get('prompt_tokens')} input"
    if not obj["rows"]:
        return "no parseable rows"
    return None


async def run_one(http, catalog_name: str, task: str, subject_id: str, effort: str = "high", tag: str = "v1") -> dict:
    import time

    from hns.client import chat
    from hns.passes.p1_discover import _usage, _write_atomic
    from hns.prompts.p1 import WINDOW_SYSTEM

    t0 = time.monotonic()
    path = DOSSIERS / catalog_name / task / f"{subject_id}.txt"
    meta = json.loads(path.with_suffix(".json").read_text())
    text = path.read_text()
    ids = {int(x) for x in re.findall(r"^#[CTP] (\d+)", text, re.M)}
    msgs = [{"role": "system", "content": WINDOW_SYSTEM}, {"role": "user", "content": text},
            {"role": "user", "content": INSTRUCTIONS[task]}]
    r = await chat(http, msgs, max_tokens=200_000, reasoning_effort=effort, cache_key=f"{catalog_name}:{task}:{subject_id}",
                   est_prompt_tokens=int(meta["est_tokens"] / TOKENS_PER_REAL),
                   meta={"pass": task.lower(), "window": f"{catalog_name}:{subject_id}", "label": tag})
    rows, rep = parse(task, r.content or "", ids)
    out = OUT / catalog_name / task / f"{subject_id}.json"
    obj = {"subject": subject_id, "task": task, "effort": effort, "tag": tag, "dossier": meta,
           "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "usage": _usage(r), "parse": rep, "rows": rows, "raw": r.content}
    why = suspect(obj)
    if why:
        # Seen 2026-12-12: a retry after a 30-min cutoff answered in 105 s with 123 reasoning tokens and 30 invalid
        # ids. Keep such answers aside (for the record) and fail the subject, so a re-run replaces it.
        side = out.parent / "_suspect" / f"{subject_id}.{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json"
        _write_atomic(side, obj | {"suspect": why})
        raise RuntimeError(f"suspect output ({why}); saved to {side.name}")
    _write_atomic(out, obj)
    return {"subject": subject_id, "task": task, "s": round(time.monotonic() - t0), "in": r.prompt_tokens,
            "out": r.completion_tokens, "reason": r.reasoning_tokens, "rows": len(rows), **rep}


def reparse(catalog_name: str, task: str, subject_id: str) -> dict:
    """Re-parse a saved output with the current parser (no API call)."""
    from hns.passes.p1_discover import _write_atomic

    out = OUT / catalog_name / task / f"{subject_id}.json"
    d = json.loads(out.read_text())
    text = (DOSSIERS / catalog_name / task / f"{subject_id}.txt").read_text()
    ids = {int(x) for x in re.findall(r"^#[CTP] (\d+)", text, re.M)}
    d["rows"], d["parse"] = parse(task, d["raw"] or "", ids)
    _write_atomic(out, d)
    return d

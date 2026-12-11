"""AI Ledger v2 wire format (minimal text lines) and its parser.

Line: <cid> <provider>[/<model>]:<rel>:<sent> ... [sw:<from>><to>:<status>] [lock:<reason>] [why:<aspect><+|->,...]
Parsed into the AI_PULSE §4 record shape (subset): {cid, m:[{p, mod, rel, sent}], sw, lock, asp}.
"""

from __future__ import annotations

import re

SCHEMA_VERSION = "ai.v2"

PROVIDERS = {
    "openai", "anthropic", "google", "meta", "mistral", "xai", "deepseek", "qwen", "microsoft", "amazon", "cohere",
    "moonshot", "subq", "local", "other",
}
PROVIDER_ALIASES = {"alibaba": "qwen", "alibaba_qwen": "qwen", "subquadratic": "subq", "open_weights_local": "local",
                    "github": "microsoft", "gemini": "google", "claude": "anthropic", "chatgpt": "openai"}
REL = {"cur": "current", "frm": "former", "try": "trialing", "con": "considering_using", "non": "non_user", "unk": "unknown"}
SWITCH = {"considering", "completed", "reverted", "recommending", "multi"}
LOCK = {"contract": "enterprise_contract", "compliance": "compliance", "employer": "employer_mandate",
        "ecosystem": "ecosystem_integration", "switching_cost": "switching_cost"}
ASPECTS = {
    "quality": "quality", "decline": "quality_decline", "coding": "coding_quality", "reasoning": "reasoning",
    "hallucination": "hallucination", "price": "price", "limits": "rate_limits", "context": "context_length",
    "speed": "speed", "outages": "reliability_outages", "tooling": "tooling_ide", "api": "api_dx", "features": "features",
    "refusals": "refusals_overcautious", "sycophancy": "personality_sycophancy", "privacy": "privacy_data",
    "trust": "company_trust", "enterprise": "enterprise_compliance", "politics": "politics",
}

_LINE = re.compile(r"^\s*[-*]?\s*(\d+)\s+(.+?)\s*$")
_MENTION = re.compile(r"^([a-z_]+)(?:/([a-z0-9][a-z0-9.\-_]*))?:([a-z]{3}):([+-]?\d)$")
_SW = re.compile(r"^sw:([a-z_]+)>([a-z_]+):([a-z]+)$")
_ASP = re.compile(r"^([a-z_]+)([+-])$")


def _prov(p: str) -> str | None:
    p = PROVIDER_ALIASES.get(p, p)
    return p if p in PROVIDERS else None


def parse_line(rest: str, rep: dict) -> dict | None:
    """Parse everything after the comment id. Unknown tokens are counted in `rep` and skipped."""
    rec: dict = {"m": [], "sw": [], "lock": None, "asp": []}
    for tok in rest.split():
        tok = tok.strip(",;")
        if m := _MENTION.match(tok):
            p, mod, rel, sent = m.groups()
            if _prov(p) and rel in REL:
                rec["m"].append({"p": _prov(p), "mod": mod or None, "rel": REL[rel], "sent": max(-2, min(2, int(sent)))})
                continue
        elif m := _SW.match(tok):
            a, b, st = m.groups()
            if _prov(a) and _prov(b) and st in SWITCH:
                rec["sw"].append({"from": _prov(a), "to": _prov(b), "st": st})
                continue
        elif tok.startswith("lock:") and tok[5:] in LOCK:
            rec["lock"] = LOCK[tok[5:]]
            continue
        elif tok.startswith("why:"):
            ok = True
            for part in filter(None, tok[4:].split(",")):
                if (a := _ASP.match(part)) and a.group(1) in ASPECTS:
                    rec["asp"].append({"a": ASPECTS[a.group(1)], "pol": a.group(2)})
                elif part in ASPECTS:  # "why:politics" without a sign
                    rec["asp"].append({"a": ASPECTS[part], "pol": "-"})
                else:
                    ok = False
            if ok:
                continue
        rep["unknown_tokens"] = rep.get("unknown_tokens", 0) + 1
    if not rec["m"]:
        return None
    if any(a["a"] == "politics" for a in rec["asp"]):  # count-only: no sentiment, no other aspects
        rec["asp"] = [{"a": "politics", "pol": "-"}]
        for m in rec["m"]:
            m["sent"] = 0
        rec["sw"], rec["lock"] = [], None
        rep["politics_records"] = rep.get("politics_records", 0) + 1
    return rec


def parse(text: str, comment_ids: set[int]) -> tuple[dict[int, dict], dict]:
    rep: dict = {}
    out: dict[int, dict] = {}
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        m = _LINE.match(line)
        if not m:
            rep["unparsed_lines"] = rep.get("unparsed_lines", 0) + 1
            continue
        cid = int(m.group(1))
        if cid not in comment_ids:
            rep["bad_cid"] = rep.get("bad_cid", 0) + 1
            continue
        rec = parse_line(m.group(2), rep)
        if rec is None:
            rep["empty_lines"] = rep.get("empty_lines", 0) + 1
            continue
        if cid in out:
            rep["dup_cid"] = rep.get("dup_cid", 0) + 1
            continue
        out[cid] = {"cid": cid, **rec}
    return out, rep

"""P1 Discover: output schema (SPEC §5.2 + LONG_CONTEXT §4), short keys on the wire.

The model writes short keys to keep output lean; `normalize()` maps them to the
SPEC names for storage. `bucket_share` is not asked for: it is computed
deterministically from the story labels and the window's comment roots.
"""

from __future__ import annotations

SCHEMA_VERSION = "p1.v1"

# SPEC §6. C1 = politics incl. tech policy: count only.
BUCKETS = {
    "A1": "Programming and software engineering",
    "A2": "AI/ML",
    "A3": "Infrastructure, cloud, devops and databases",
    "A4": "Security and privacy (technical)",
    "A5": "Hardware, electronics and embedded",
    "A6": "Web, mobile and design/UX",
    "A7": "Open source and dev tools",
    "A8": "Startups, VC and the business of tech",
    "A9": "Tech companies and products",
    "A10": "Crypto and blockchain",
    "A11": "Careers and work in tech",
    "B1": "Science",
    "B2": "Math",
    "B3": "Space",
    "B4": "Health, medicine and biology",
    "B5": "History",
    "B6": "Economics and finance (non-political)",
    "B7": "Culture, books, arts and language",
    "B8": "Philosophy and psychology",
    "B9": "Energy and engineering (non-political)",
    "B10": "Other curiosity",
    "C1": "Politics, government, elections and policy, including tech policy and regulation",
    "C2": "General news, crime and disasters",
    "C3": "Sports, celebrity and entertainment gossip",
    "C4": "Unclear",
}

# `person` and `political` exist so the model has somewhere to put them;
# code drops both kinds (no sentiment about individuals, C1 count-only).
KINDS = [
    "language", "framework", "library", "database", "company", "product", "platform",
    "crypto_asset", "ai_model", "hardware", "concept", "other", "person", "political",
]
DROP_KINDS = {"person", "political"}

CLAIMS = ["will_replace", "will_fail", "will_succeed", "will_happen", "wont_happen", "timeline"]
RETRO_KINDS = ["aged_well", "aged_badly", "i_was_wrong", "turned_out", "in_hindsight", "remember_when"]
COMPLAINT_KINDS = ["complaint", "request"]


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": props,
        "required": required or list(props),
        "additionalProperties": False,
    }


_INT = {"type": "integer"}
_STR = {"type": "string"}
_IDS = {"type": "array", "items": _INT}

SCHEMA = _obj(
    {
        # every #S story in the window
        "labels": {
            "type": "array",
            "items": _obj({"id": _INT, "b": {"type": "string", "enum": list(BUCKETS)}, "t": _STR}),
        },
        "meta_ids": _IDS,  # stories about HN itself
        "entities": {
            "type": "array",
            "items": _obj(
                {
                    "n": _STR,  # name
                    "k": {"type": "string", "enum": KINDS},
                    "al": {"type": "array", "items": _STR},  # aliases seen
                    "c": _INT,  # comments mentioning it (approx)
                    "pos": _INT,
                    "neg": _INT,
                    "neu": _INT,
                    "ev": _IDS,  # up to 3 comment ids
                }
            ),
        },
        "newcomers": {"type": "array", "items": _STR},
        "moments": {"type": "array", "items": _obj({"what": _STR, "ev": _IDS})},
        "predictions": {
            "type": "array",
            "items": _obj(
                {
                    "cid": _INT,
                    "entity": _STR,
                    "claim": {"type": "string", "enum": CLAIMS},
                    "horizon": _STR,  # "5y", "2030", or "" when none stated
                    "gist": _STR,
                }
            ),
        },
        "retrospectives": {
            "type": "array",
            "items": _obj(
                {
                    "cid": _INT,
                    "entity": _STR,
                    "kind": {"type": "string", "enum": RETRO_KINDS},
                    "year": _INT,  # year referred to, 0 if unknown
                }
            ),
        },
        "complaints": {
            "type": "array",
            "items": _obj(
                {
                    "cid": _INT,
                    "entity": _STR,
                    "kind": {"type": "string", "enum": COMPLAINT_KINDS},
                    "issue": _STR,
                    "sev": _INT,  # 1 minor, 2 real pain, 3 dealbreaker
                }
            ),
        },
    }
)

RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "p1_discover", "strict": True, "schema": SCHEMA}}

# Gap fill: label only the listed stories.
GAP_SCHEMA = _obj(
    {"labels": {"type": "array", "items": _obj({"id": _INT, "b": {"type": "string", "enum": list(BUCKETS)}, "t": _STR})}}
)
GAP_RESPONSE_FORMAT = {"type": "json_schema", "json_schema": {"name": "p1_gaps", "strict": True, "schema": GAP_SCHEMA}}


def normalize(raw: dict) -> dict:
    """Short wire keys -> SPEC names. Input is already validated and filtered."""
    return {
        "story_labels": [{"story_id": x["id"], "bucket": x["b"], "subtopic": x["t"]} for x in raw["labels"]],
        "meta_story_ids": raw["meta_ids"],
        "entities": [
            {
                "name": e["n"],
                "kind": e["k"],
                "aliases_seen": e["al"],
                "mentions_approx": e["c"],
                "sentiment": {"pos": e["pos"], "neg": e["neg"], "neutral": e["neu"], "net": e["pos"] - e["neg"]},
                "evidence_ids": e["ev"],
            }
            for e in raw["entities"]
        ],
        "newcomers": raw["newcomers"],
        "moments": [{"what": m["what"], "evidence_ids": m["ev"]} for m in raw["moments"]],
        "predictions": [
            {"cid": p["cid"], "entity": p["entity"], "claim": p["claim"], "horizon": p["horizon"] or None, "gist": p["gist"]}
            for p in raw["predictions"]
        ],
        "retrospectives": [
            {"cid": r["cid"], "entity": r["entity"], "kind": r["kind"], "refers_to_year": r["year"] or None}
            for r in raw["retrospectives"]
        ],
        "complaints": [
            {"cid": c["cid"], "entity": c["entity"], "kind": c["kind"], "issue": c["issue"], "severity": c["sev"]}
            for c in raw["complaints"]
        ],
    }

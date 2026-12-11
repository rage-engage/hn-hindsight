"""Content rules enforced in code (CLAUDE.md): C1 is count-only, no usernames, no people.

These run on every pass output after parsing and before anything is stored as a
result. Prompts ask for the same things; this is the second line of defence.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

# Political and tech-policy terms (C1). An entity, moment or tag whose text matches
# is dropped. Biased towards dropping: a lost borderline item costs little.
_POLITICAL = [
    r"politic\w*", r"elections?", r"electoral", r"vot(e|es|ing|ers?)", r"ballots?", r"campaign(s|ing)?",
    r"democrats?", r"democratic party", r"republicans?", r"gop", r"tory|tories", r"labour party", r"conservative party",
    r"congress\w*", r"senat(e|or|ors)", r"parliament\w*", r"white house", r"supreme court", r"scotus",
    r"president\w*", r"prime minister", r"governor", r"mayor", r"legislat\w*", r"lawmakers?", r"regulations?", r"regulatory",
    r"antitrust", r"sanctions?", r"tariffs?", r"export controls?", r"executive order",
    r"gdpr", r"ccpa", r"digital markets act", r"digital services act", r"ai act", r"chips act", r"section 230", r"net neutrality", r"kosa",
    r"ftc", r"fcc", r"doj", r"department of justice", r"european commission", r"eu commission", r"nsa", r"cia", r"fbi",
    r"trump\w*", r"biden", r"harris", r"obama", r"putin", r"xi jinping", r"zelensk\w*", r"netanyahu", r"department of government efficiency",
    r"maga", r"brexit", r"immigration", r"abortion", r"gun control", r"war in \w+", r"ukraine war", r"gaza", r"hamas",
]
POLITICAL_RE = re.compile(r"\b(?:" + "|".join(_POLITICAL) + r")\b", re.I)


def is_political(*texts: str) -> bool:
    return any(t and POLITICAL_RE.search(t) for t in texts)


@lru_cache(maxsize=1)
def _dictionary() -> frozenset[str]:
    words: set[str] = set()
    for p in ("/usr/share/dict/words", "/usr/share/dict/web2a"):
        f = Path(p)
        if f.exists():
            words.update(w.strip().lower() for w in f.read_text(errors="ignore").split())
    return frozenset(words)


_WORD = re.compile(r"[A-Za-z0-9_\-]{4,}")


def username_hits(text: str, handles: set[str]) -> list[str]:
    """Words in `text` that are author handles from the window and not ordinary words.

    `handles` is lowercased. Handles that are dictionary words ("rust", "apple") cannot be
    told apart from normal text and are ignored; everything else is flagged.
    """
    if not text or not handles:
        return []
    d = _dictionary()
    return [w for w in _WORD.findall(text) if (lw := w.lower()) in handles and lw not in d]


def redact_usernames(text: str, handles: set[str]) -> tuple[str, int]:
    hits = set(username_hits(text, handles))
    for h in hits:
        text = re.sub(rf"\b{re.escape(h)}\b", "[user]", text)
    return text, len(hits)

"""HN HTML -> compact plain text for the windows (SPEC §5.1).

- `<p>` becomes a newline; `<i>x</i>` becomes `*x*` (emphasis often carries sarcasm).
- Links keep their visible text (max 100 chars), plus the domain if the text doesn't show it.
- `<pre><code>` is kept; blocks over CODE_MAX_LINES keep the first 20 and last 5 lines.
- Entities are unescaped. Any line starting with `#` gets a leading space, so only the packer's
  own `#S` / `#C` header lines start with `#`.
"""

from __future__ import annotations

import html
import re
from urllib.parse import urlparse

CODE_MAX_LINES = 40
CODE_HEAD, CODE_TAIL = 20, 5
LINK_TEXT_MAX = 100

_PRE = re.compile(r"<pre>\s*<code>(.*?)</code>\s*</pre>", re.S | re.I)
_A = re.compile(r"<a\s[^>]*?href=\"([^\"]*)\"[^>]*>(.*?)</a>", re.S | re.I)
_I = re.compile(r"</?i>", re.I)
_P = re.compile(r"<p>", re.I)
_TAG = re.compile(r"<[^>]+>")
_BLANKS = re.compile(r"\n{2,}")
_CODE_TOKEN = "\x00CODE{}\x00"


def domain(url: str | None) -> str:
    if not url:
        return ""
    try:
        host = urlparse(url).netloc.lower()
    except ValueError:
        return ""
    host = host.split("@")[-1].split(":")[0]
    return host[4:] if host.startswith("www.") else host


def _code_block(raw: str) -> str:
    code = html.unescape(_TAG.sub("", raw)).strip("\n")
    lines = code.split("\n")
    if len(lines) > CODE_MAX_LINES:
        n = len(lines) - CODE_HEAD - CODE_TAIL
        lines = lines[:CODE_HEAD] + [f"[… {n} lines of code elided]"] + lines[-CODE_TAIL:]
    return "\n".join(lines)


def _link(m: re.Match) -> str:
    href = html.unescape(m.group(1))
    text = html.unescape(_TAG.sub("", m.group(2))).strip()
    if len(text) > LINK_TEXT_MAX:
        text = text[: LINK_TEXT_MAX - 1] + "…"
    d = domain(href)
    if not text:
        return f"({d})" if d else ""
    if d and d not in text.lower():
        return f"{text} ({d})"
    return text


def clean_html(s: str | None) -> str:
    if not s:
        return ""
    codes: list[str] = []

    def stash(m: re.Match) -> str:
        codes.append(_code_block(m.group(1)))
        return "\n" + _CODE_TOKEN.format(len(codes) - 1) + "\n"

    s = _PRE.sub(stash, s)
    s = _A.sub(lambda m: _link(m).replace("<", "&lt;"), s)
    s = _I.sub("*", s)
    s = _P.sub("\n", s)
    s = _TAG.sub("", s)
    s = html.unescape(s)
    for i, code in enumerate(codes):
        s = s.replace(_CODE_TOKEN.format(i), code)
    s = _BLANKS.sub("\n", s.replace("\r", "")).strip()
    return "\n".join((" " + ln) if ln.startswith("#") else ln for ln in s.split("\n"))


def clean_title(s: str | None) -> str:
    return " ".join(html.unescape(s or "").split())


_FORMATS = (("Ask HN", "ask"), ("Show HN", "show"), ("Launch HN", "launch"), ("Tell HN", "tell"))


def story_format(title: str) -> str:
    """Ask/Show/Launch/Tell HN are formats, not topics (SPEC §5.1)."""
    t = title.lstrip()
    for prefix, fmt in _FORMATS:
        if t.startswith(prefix):
            return fmt
    return "link"

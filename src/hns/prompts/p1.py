"""P1 Discover prompt. Versioned; the ledger records a hash of the full messages."""

from __future__ import annotations

from hns.schemas.p1 import BUCKETS

PROMPT_VERSION = "p1.v1"

# Shared by every pass that reads a window (P1, P3). It is part of the cached
# prefix, so it must stay byte-identical across passes.
WINDOW_SYSTEM = "You are a careful analyst of Hacker News discussions."

_BUCKET_LINES = "\n".join(f"  {k}: {v}" for k, v in BUCKETS.items())

INSTRUCTIONS = f"""The message above is one window of Hacker News: whole threads, in story order.
Format:
  #S <story id> | <date> | pts <points> | cmts <comments> | <domain or self> | <title>   (a story, optionally followed by its text)
  #C <comment id> ^<parent id> | <comment text>                                         (a comment, in reply-tree order)
A very large thread may be split; its #S header is then repeated.

Annotate the whole window. Return one JSON object with these fields.

1. labels: one entry for EVERY distinct #S story in the window, including stories with no comments.
   id = the story id. b = one bucket code. t = a short lowercase subtopic slug, 1-3 words joined by "-" (e.g. "rust-async", "llm-coding-tools", "solar-panels").
   Buckets:
{_BUCKET_LINES}
   C1 includes tech policy, regulation, antitrust, lawsuits by governments, elections, politicians and government agencies.
   Label by what the story and its discussion are mainly about.

2. meta_ids: ids of stories about Hacker News itself (moderation, YC's HN, HN culture). Usually empty.

3. entities: up to 300 named, NON-political things discussed in the window, most-discussed first: programming languages, frameworks, libraries, databases, companies, products, platforms, crypto assets, AI models, hardware, and concepts.
   n = canonical lowercase name ("rust", "postgresql", "gpt-4", "apple"). k = kind. al = other spellings seen in the window.
   c = approximate number of comments that mention it. pos / neg / neu = how many of those comments are positive / negative / neutral toward it (they should add up to about c).
   ev = 1 to 3 comment ids (#C ids) that mention it. Always give at least one id.
   Skip anything that appears only in C1 stories. People go under kind "person" and anything political (governments, parties, agencies, laws, regulations, politicians) under kind "political"; both are discarded, so do not spend effort on them.

4. newcomers: names from entities that look new or suddenly surging in this window (just launched, "first time I hear of it", a sudden wave of discussion).

5. moments: up to 10 notable non-political events visible in the window (launches, releases, outages, acquisitions, breaches, shutdowns, records). what = at most 12 words. ev = 1 to 3 story or comment ids.

6. predictions: every comment that makes a concrete forward-looking claim about a technology, product, company, market or scientific development.
   cid = the comment id. entity = what the claim is about (lowercase name). claim = will_replace | will_fail | will_succeed | will_happen | wont_happen | timeline.
   horizon = the time frame if stated ("2y", "10y", "2030"), else "". gist = a paraphrase of the claim in at most 15 words.
   Not predictions: vague hopes, questions, jokes, and claims about politics or about individual people.

7. retrospectives: every comment that looks back at how an earlier claim, decision or technology turned out.
   kind = aged_well | aged_badly | i_was_wrong | turned_out | in_hindsight | remember_when. year = the year referred to, or 0 if unclear.

8. complaints: comments with a concrete complaint about, or a feature request for, a specific technology, product, service or company.
   kind = complaint | request. issue = a short lowercase slug for the problem ("compile-times", "battery-life", "pricing", "missing-dark-mode").
   sev = 1 (minor gripe), 2 (real ongoing pain), 3 (dealbreaker: stopped using it or refuses to).
   Skip generic negativity with no specific issue.

Rules:
- Every id you output must be copied exactly from a #S or #C line in this window.
- No usernames anywhere in the output. Never rate or describe individual people.
- C1 (political) stories get a label and nothing else: no entities, moments, predictions, retrospectives or complaints from them.
- Output JSON only."""

GAP_INSTRUCTIONS = """The message above is one window of Hacker News (#S = story, #C = comment).
Label ONLY these stories: {ids}.
For each: id = the story id, b = one bucket code, t = a short lowercase subtopic slug (1-3 words joined by "-").
Buckets:
""" + _BUCKET_LINES + """
C1 includes tech policy, regulation, antitrust, elections, politicians and government agencies.
Return JSON only: {{"labels": [...]}}."""

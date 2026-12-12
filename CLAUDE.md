# hn-hindsight (formerly hackernews-sweep)

This is our entry for Subquadratic's **Contextmaxxing Competition**.

We read every Hacker News story and comment (2006 → Nov 2026, ~49M items) with **SubQ Savant** (`subq-savant-1.4`, 4M context) across multiple passes. The model decides what to track, groups it into "races", and picks the time scales.

The outputs are:
- a multi-scale chart gallery
- a findings report
- a topic-mix analysis (hacking vs. curiosity vs. off-topic)
- animated bar chart race videos of the best races

## Read first

1. `docs/SPEC.md`: what we're building and why, including the conversation that led here, the data and API facts, and every pass.
2. `docs/PLAN.md`: the phases, checkpoints, deadlines (JST) and risks. Follow it in order, and tick the boxes as you go.
3. `docs/AI_PULSE.md`: Gio's AI usage and sentiment module. It covers who uses OpenAI, Claude, Gemini and others, sentiment, switching intent vs. actual switches, and lock-in, week by week. It's high priority, and its AI Ledger call is chained right after P1 for windows ≥ 2022-11 (the ChatGPT launch).
4. **`docs/LONG_CONTEXT.md`: how we meet the judges' golden rule** ("don't build anything that can be solved with 100k context or vector RAG"). It covers the new P1 tags, the Judge on raw input, the L1–L4 long-context tasks and the ablation harness. **It overrides the other docs where they conflict.**

## Rules

**Deadlines**
- The free API period ends "through Sunday", Dec 13. Confirm the exact time.
- The contest closes **Wed Dec 16, 16:59 JST**.
- Savant-heavy passes come first. Build the other parts while they run.

**Before any full pass**
- Print the token and cost estimate.
- **Wait for Gio's go-ahead.** Small pilots and smoke tests don't need one.

**Secrets and git**
- The API key is in `.env`, probably as `SUBQ_API_KEY`. Check the name **without printing the value**.
- Never log, echo or commit the key.
- The repo will be **public**, so never commit `.env`, `data/`, `runs/` or full windows.

**Content rules**
- **Politics (bucket C1, including tech policy) is count-only.** No entity extraction, sentiment, races, captions, quotes or findings. Enforce this in code, not just in prompts.
- **No usernames** in prompts, outputs or videos.
- No published per-user stats, and no sentiment races about individual people.
- The one exception is AI Pulse:
  - It may count distinct authors via `HMAC-SHA256(HNS_SALT, by)`, joined in DuckDB **after** extraction.
  - Publish aggregates only, with **k ≥ 20** authors per cell.
  - The hash table stays in `data/`.
  - L4 journey prompts may contain pseudonymous tags (`@u_<8 hex>`), never usernames.

**Long-context rules**
- **Tag locally, reason over whole subjects.** Time windows are only for tagging (P1, P3, AI Ledger).
- Reasoning steps (Judge, L1–L4, P4) get one context per subject or person, holding its **full history**. Split by subject, never by time.
- **No prose summaries ever feed a reasoning step.** Use raw text or deterministic tables only.
- The P1 tags (`predictions`, `retrospectives`, `complaints`) must be in the schema **before the full P1 run**.
- Quotes in videos are ≤20 words, linked to the HN item, and credited as "HN comment, <month year>".

**Runs**
- Make every LLM call resumable and idempotent.
- Log every call to `runs/ledger.jsonl` with its usage fields (see SPEC §9).
- Use streaming with long timeouts.
- Wrap long runs in `caffeinate -dimsu` (this is an Intel MacBook Pro).

**API details**
- Send `max_tokens`, not `max_completion_tokens`.
- Input plus `max_tokens` must be ≤ 4M.
- Reasoning tokens count toward `max_tokens`, and content can be null when the limit is hit.

**Caching**
- Keep the window text **byte-identical and first** in the prompt across P1 and P3, so the cached prefix is reused.
- The window must be **its own user message**: system message, then user(window), then user(instructions). Also send `prompt_cache_key=<window_id>`. Use `client.window_messages()`. Putting the window and instructions in one message gets **zero** cache hits (measured; see `reports/api_probe.md`).
- Cached tokens still count toward the 5M input-tokens-per-minute limit, so caching saves money, not time.

**Logging progress**
- Record decisions and progress in the "Progress log" at the bottom of `docs/PLAN.md`.
- Put generated reports in `reports/`.

## API quick reference

```python
from openai import OpenAI
client = OpenAI(base_url="https://api.subq.ai/v1", api_key=os.environ["SUBQ_API_KEY"])
client.chat.completions.create(
    model="subq-savant-1.4",
    messages=[...],
    max_tokens=...,
    reasoning_effort="low|high|max",
    response_format={"type": "json_schema", ...},
    stream=True,
)
```

- **Pricing:** $0.10/M input, $0.01/M cached input, $0.50/M output.
- **Opus 5.5 comparison constants:** $4/M input, $0.20/M cache read, $20/M output, with a 1M context and 128K max output.

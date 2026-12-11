# AI Pulse — module spec

> Gio's personal-interest module. It's part of `hackernews-sweep`, but it has its own fixed schema and **doesn't depend on the Judge**, so it can run as soon as the P1 pilot is validated.
>
> Read `docs/SPEC.md` first for the data, the API and the global rules.
>
> **Update:** `docs/LONG_CONTEXT.md` L4 replaces the database-join version of intent → action with **switching journeys**. Those are split by person, so each context holds the full 2022-11→2026-12 AI history of a batch of authors. The join stays as the ablation baseline.

## 1. The ask (Gio, 2026-12-10)

> "I would like to know how many people are using OpenAI/Claude and Gemini and others at a given time and track the sentiment. Things I want to track is also the tricky things like *'I think OpenAI really dropped the ball here I may go to Claude or something'*. A tricky sentence like that means they're still using OpenAI but have negative sentiment towards it and positive towards Claude. They could be enterprise locked in or whatever. That is a whole data set I want to explore: people who moved and people who are **thinking** about moving, and popularity and praise for weeks in a month. People like to look at Steam chart player lines, but this could be way more in depth as we would have popularity *and* sentiment."

**In one line:** Steam Charts for AI assistants, built from what HN commenters actually say. It shows usage, sentiment, praise, switching intent, completed switches and lock-in, week by week, for every major provider and model.

## 2. What we measure, and how to label it

Every number is **self-reported by HN commenters**. It's a sharp proxy for what technical early adopters actually use and feel, so label charts "self-reported active users among HN commenters". It is not market share.

**Scope**
- Windows from **2022-11** (the ChatGPT launch, Nov 30, 2022) through **2026-12-11**. (Gio, 2026-12-11: "start small". This replaces the earlier 2020-01 start.)
- Pilot first on Nov 2022 → Mar 2023 (ChatGPT → GPT-4), plus one 2025 window.

## 3. Entities

Track three levels, linked to each other:

**Provider**
- openai, anthropic, google, meta, mistral, xai, deepseek, alibaba_qwen, microsoft, amazon, cohere, subquadratic
- `open_weights_local`: the Ollama / llama.cpp / "I run it locally" crowd
- `other`

**Product surface**
- chatgpt_app, openai_api, codex, claude_app, claude_api, claude_code
- gemini_app, ai_studio, vertex, bard (legacy)
- github_copilot, ms_copilot, cursor, windsurf, perplexity
- … extensible

Tools like Cursor and Perplexity are surfaces that **use several providers' models**. Record the model or provider when the comment says it.

**Model:** e.g. gpt-4, gpt-4o, o1, sonnet-3.5, opus-4, gemini-2.5-pro, llama-3. Canonicalize the names in an alias table that Savant builds from the pilot, then Gio approves it.

**Treat every provider identically:** same prompts, same rules, and a human validation set balanced across providers. That includes Anthropic and Subquadratic (the model doing the reading).

## 4. Per-comment extraction (the "AI Ledger" pass)

**Input (Gio approved, 2026-12-11; replaces the full-window design):** **selected text**, not full windows. Re-sending each 500K window from cache would count 2.6–4B tokens against the 5M/min limit (cached tokens count), adding 18–30 h. The selection is built deterministically in DuckDB:
- every thread whose story title matches the AI alias list, in full;
- every other comment that matches the alias list, with its parent comment and its story title.

Selected text is packed into its own ~500K windows (same `#S`/`#C` format, story order), so threads stay intact where it matters.

**Timing:** runs as its own pass after (or interleaved with) P1, sharing the same rate limiter. *(Superseded: chaining right after each P1 call to hit the cached prefix.)*

**Sharding:** if one selected-text window would produce more than ~100K output tokens, split it into smaller windows (the input is already selected, so smaller windows cost little extra).

**What to extract:** one record for **every comment that mentions any AI assistant, model, provider or AI coding tool**. Skip comments that only mention "AI" generically.

### Record schema

Use short keys and enums to keep output lean, and enforce them with `response_format`.

```json
{
  "cid": 38012345,
  "m": [
    {
      "p": "openai",              // provider (canonical id)
      "s": "chatgpt_app",         // surface (optional)
      "mod": "gpt-4",             // model (optional)
      "rel": "current",           // current | former | trialing | considering_using | non_user | unknown
      "ev": "implied",            // explicit | implied
      "who": "self",              // self | team_or_company | others | general
      "ctx": "work",              // work | personal | both | unknown
      "lock": "enterprise_contract", // null | enterprise_contract | compliance | employer_mandate | ecosystem_integration | switching_cost | other
      "sent": -1,                 // -2..+2 toward this entity
      "asp": [["quality_decline","-"]],   // aspects with polarity (list below)
      "use": ["coding"],          // coding | writing | research | agents | data | images | voice | learning | other
      "conf": 0.8
    }
  ],
  "sw": [                         // switching events stated in this comment
    {"from":"openai","to":"anthropic","st":"considering","why":["quality_decline"]}
  ],
  "flags": ["sarcasm"]            // sarcasm | joke | launch_reaction | poll_answer | quoting_other
}
```

- `st` (switch status) is one of: `considering`, `completed`, `reverted`, `recommending_others`, `multi_homing`.

### Aspects (`asp`)

| Area | Aspects |
|---|---|
| Quality | `quality`, `quality_decline` ("nerfed"), `coding_quality`, `reasoning`, `hallucination` |
| Cost and access | `price`, `rate_limits`, `context_length` |
| Performance | `speed`, `reliability_outages` |
| Product | `tooling_ide`, `api_dx`, `features` |
| Behavior | `refusals_overcautious`, `personality_sycophancy` |
| Trust | `privacy_data`, `company_trust` |
| Business | `enterprise_compliance` |
| Excluded | `politics` |

**The `politics` aspect is count-only.** It is excluded from every chart and finding, per SPEC §11. If a comment's AI talk is purely political, record it with the `politics` aspect and nothing else.

### Golden examples

These must pass in the unit or eval tests.

**1. Gio's example**

> "I think OpenAI really dropped the ball here I may go to Claude or something"

- openai: `rel=current` (implied), `who=self`, `sent=-1`, `asp=[quality_decline -]`
- anthropic: `rel=considering_using`, `sent=+1` (mild)
- `sw=[openai→anthropic, considering]`

**2. Enterprise lock-in**

> "We're stuck on Azure OpenAI because of our enterprise agreement, but honestly Claude is way better for code."

- openai (surface: azure): `rel=current`, `who=team_or_company`, `ctx=work`, `lock=enterprise_contract`, `sent=-1`
- anthropic: `rel=non_user` or `trialing` (per the wording), `sent=+2`, `asp=[coding_quality +]`

**3. Completed switch**

> "Cancelled my ChatGPT sub last month, Gemini does everything I need for half the hassle."

- openai: `rel=former`
- google: `rel=current`
- `sw=[openai→google, completed]`

**4. Sarcasm**

> "Oh great, another 'revolutionary' model that can't count the r's in strawberry."

- Sentiment is negative toward whichever provider the **thread** is about. This is why the window keeps threads intact.
- `flags=[sarcasm]`

**5. Reverted**

> "Tried moving the team to Gemini, came crawling back to Claude after two weeks."

- `sw=[anthropic→google, reverted]`
- anthropic: `rel=current`, `sent=+1`

**6. Others, not self**

> "Everyone at my company uses Copilot but I find it useless."

- microsoft/github_copilot: `who=team_or_company`, `rel=current`, `sent=-1`

Expand this set to ~150 hand-labeled comments from the pilot, balanced across providers and including the hard cases. Score each field separately (relation, sentiment, switch status, lock-in), and report the scores in the README.

### Validation

- The output passes the schema.
- Every `cid` exists in the window.
- **Coverage check:** a DuckDB keyword pre-scan over each window (alias list) finds candidate comments. Any candidate with no record is listed for a cached follow-up call.
- Spot-check that `rel=current` with `ev=implied` is used sensibly. Report the share of implied usage.

## 5. Counting **people**, not just comments (aggregate-only)

"How many people use X" and "people who moved" need distinct authors. This is done **deterministically, outside the LLM**, with strict privacy rules:

**How it works**
- After extraction, join `cid` to the raw `by` field in DuckDB.
- Replace it immediately with `HMAC-SHA256(salt, by)`. The salt is `HNS_SALT` in `.env` and is never committed.
- Usernames never enter prompts, outputs, reports, the Explorer or videos. The table that links each hash to its comments lives only in `data/` (git-ignored).
- **One exception for L4 journeys** (`docs/LONG_CONTEXT.md` §5):
  - Prompts may contain pseudonymous tags (`@u_<first 8 hex of the HMAC>`) so Savant can follow one person's history, but never usernames.
  - Per-author journey outputs stay in `data/l4/` and are never published.

**Publishing rules**
- Publish **aggregates only**.
- **k-anonymity:** don't publish any cell, cohort or flow with fewer than **20** distinct authors. Merge it into a wider cell (e.g. month instead of week) or drop it.
- No leaderboards of users, and no per-user timelines.

This replaces the blanket "no per-user stats" rule *for this module only*: per-user data exists internally as salted hashes for aggregation, and nothing per-user is ever shown.

## 6. Metrics (weekly; monthly when k is too small; daily around launches)

| Metric | Definition |
|---|---|
| **WASU**: weekly active self-reported users | Distinct authors with `rel=current` and `who=self` for provider/model X in the week. **The "Steam player count" line** |
| Usage share | WASU_X / Σ WASU. Also report the **multi-homing rate** (authors reporting ≥2 providers as current within 30 days) |
| Mindshare | Share of all mentions, whatever the relation |
| Net sentiment | Mean `sent` scaled to −1..+1, Bayesian-smoothed, with a 90% interval band |
| Praise rate | Share of mentions with `sent ≥ +1` |
| Unhappy users | Current users with `sent ≤ −1` |
| **Stuck** | Unhappy current users who give a `lock` reason. The "unhappy but locked in" quadrant |
| **Churn intent index** | Authors with a `considering` switch away from X ÷ WASU_X |
| Switch flows | from → to matrices per month, split by status: considering, completed, reverted |
| **Intent → action conversion** | Of authors who said they were *considering* leaving X in month M, the share who later report a *completed* switch, or `rel=current` with the target, within 30/90/180 days. Also: the share still on X, the median time to switch, and the revert rate. k ≥ 20 per published cohort. **Computed from the L4 journeys**, with the deterministic join reported as the baseline in the ablation |
| Reasons | Aspect × provider × month heatmaps: why people leave, why they arrive, what they praise |
| Launch impact | Event study: WASU, sentiment and praise from 4 weeks before to 4 weeks after each release |

**Launch markers:** detect them from HN **stories** themselves (titles such as "Introducing GPT-4" or "Claude 3.5 Sonnet"). That way the release timeline is self-contained, with no external data. Savant proposes a list of releases from the P1 `moments` and story titles, and Gio approves it.

## 7. Outputs

**AI Pulse section in the Explorer**

1. **The Steam chart:** WASU lines per provider, with a toggle to models and launch markers. Click any point to see the underlying comments.
2. Sentiment lines with bands, plus a praise-rate view.
3. **Gapminder bubbles**, animated weekly: x = usage share, y = net sentiment, size = mentions. This is the most viral candidate.
4. **Switching Sankey** per quarter, animatable month by month. A "considering" vs. "completed" toggle shows the talk vs. the walk.
5. The **intent → action funnel**: "N% of people who threatened to leave actually left."
6. The **unhappy-but-stuck** chart: lock-in reasons by provider.
7. Reasons heatmaps.
8. A bar chart race of AI providers and models, using the main renderer.

**Other outputs**
- `reports/ai_pulse_findings.md` feeds the global `FINDINGS.md`. Examples of the kind of question it answers (to be tested, not assumed): which launch moved the most users, which provider has the most "stuck" users, and how fast intent turns into action.
- **Animation candidates for `picks.yaml`:** the Gapminder bubbles, the provider bar race, the switching flows and the WASU line race.

## 8. Cost (estimate — recompute after P0)

*(Superseded: the scope is now 2022-11 → 2026-12-11, about 1.5B tokens, and the rate limit caps throughput at 5M tokens/min including cached tokens. See `reports/api_probe.md`. Recompute after P0.)* These numbers assume ~740 windows (2020-01 → 2026-11, ~2.5B tokens), ~250M output tokens (including reasoning), and 2–3 output shards per AI-heavy window.

| | Savant | Opus 5.5 equivalent |
|---|---|---|
| Run right after P1 (cache hit) | **~$170** | ~$15,400 |
| Cold (first call uncached) | ~$400 | ~$15,400 |

During the free period this costs **≈ $0**, so schedule it before the cutoff, right behind P1.

## 9. Pilot plan

1. Windows for **Nov 2022 → Mar 2023** (ChatGPT launch → GPT-4) plus **one 2025 window**.
2. Run the AI Ledger with `reasoning_effort` `high`, and `low` on 2 windows for comparison.
3. Check that the golden examples pass. Gio labels ~150 pilot comments, and we score each field.
4. Draw quick versions of the Steam chart and the switch matrix for the pilot months.
5. **CHECKPOINT (Gio):** approve the schema, the alias table and the effort setting. Then add the AI Ledger call to the full P1 run for every window ≥ 2022-11.

# hn-hindsight (formerly hackernews-sweep) — Spec

> Working public title: **Orange Site Olympics** (not final).
> Owner: Gio. Spec written 2026-12-10 (JST), for handoff to Claude Code on Gio's Mac.
> Companion docs: `docs/PLAN.md` (phases, checkpoints, schedule), `docs/AI_PULSE.md` (the AI usage and sentiment module), **`docs/LONG_CONTEXT.md` (long-context tasks and ablations; it overrides this doc where they conflict)** and `CLAUDE.md` (rules).

---

## 0. TL;DR

Read **every Hacker News story and comment ever posted** (~6.3M stories, ~43M comments, Oct 2006 → Nov 2026) with **SubQ Savant**, in big ~3.5M-token windows, over several passes. The model itself decides:

- **what** is worth tracking (languages, frameworks, companies, products, ideas),
- **how to group them** into competing "races",
- **when** each competitor enters, and **which time scales and sections** (eras) make each race interesting.

We first output **lots of static charts at multiple time scales** plus a **findings report** (the surprises). Then we pick the best ones and **animate them as bar chart race videos**, in the style of the YouTube "Olympic medals over time" videos.

We also measure **what HN is really about**: hacking and startups vs. other intellectually curious topics vs. off-topic general news, over time. That tests HN's own guideline: *"Anything that good hackers would find interesting. That includes more than hacking and startups."*

**Politics is counted in the topic mix and never analyzed.**

This is our entry for Subquadratic's **Contextmaxxing Competition**.

---

## 1. The request and how we got here

### 1.1 The contest (announcement as posted by Subquadratic)

> We're giving away $40,000 in cash/credit for your best builds with SubQ Savant.
> - $20K grand prize
> - $5K best coding application
> - $5K best document intelligence
> - $5K best agent workflow
> - $5K most viral (decided by your views, likes, and reposts)
> - Winners will be paid in half cash and half API credits.
>
> We're judging on use of long context, technical execution, usefulness, and originality so think big.
> Savant is free through Sunday on our API, OpenCode, and Vercel.
> To enter: post your project on X with the repo and a demo, tag `@subquadratic` with the hashtags #BuiltWithSavant + #contest and submit your entry form in the link below. Contest ends Dec 15, 11:59pm PT.

- **Deadline:** Dec 15, 11:59pm PT = **Wed Dec 16, 16:59 JST**.
- **Free period:** "through Sunday" (Dec 13). Confirm the exact cutoff and timezone in the official rules, which are linked in the comments of their X post.
- **Target categories:** most viral, document intelligence, and the grand prize.

### 1.2 The conversation, condensed

1. **First brainstorm.** One idea per prize category: a "never-compact" agent harness, a PR reviewer that knows the repo's full history, an earnings "promise tracker", and a year-in-review of your own data.
2. **Gio's pushback.** 4M context isn't fundamentally different from the 1M of frontier models. Real agents fill context with *working* memory (tool calls, diffs, outputs), not just history, so "never compact" isn't credible.
   **Agreed.** Savant's real edge is **price plus recall at depth**, and it is strongest on **read-heavy** workloads.
3. **Gio's push for ambition.** The contest wants lots of input **and** output. We want the reaction "Opus is too pricey to run that, but Savant isn't."
   - Price check: Savant is $0.10/M input, $0.01/M cached input and $0.50/M output. Opus 5.5 is $4/M input, $0.20/M cache reads and $20/M output, with a 1M context and 128K max output.
   - At those prices, Savant is roughly 20–40x cheaper, and it can do things Opus can't do at any price.
4. **Gio's idea (chosen).** Dump HN comments, do trend and sentiment analysis, and turn it into bar chart race videos.
   - **The gimmick:** the model judges what fills in where, and sets the time scale.
   - Multiple passes over the data are fine.
5. **Gio's refinements (final brief):**
   - Output data at **multiple time scales and sections** first, then choose the best or most interesting to animate.
   - **The surprise is what we find.** Produce a findings report.
   - **Ignore politics and general news.**
   - **Measure the tech vs. general ratio**, and test HN's guideline about "more than hacking and startups."
6. **Gio's personal-interest module: AI Pulse.** Track how many people use OpenAI, Claude, Gemini and others week by week, and how they feel about them.
   - Include the tricky cases: "I think OpenAI really dropped the ball, I may go to Claude" means a *current* OpenAI user, negative on OpenAI, positive on Claude, and *considering* a switch.
   - Track enterprise lock-in, people who **moved** and people **thinking about moving**.
   - "Like Steam Charts player lines, but with popularity *and* sentiment."
   - Full spec: `docs/AI_PULSE.md`.
7. **The judges' golden rule (flagged by Gio):** "Don't build anything that can be solved with 100k context or standard vector RAG. Build something that structurally breaks if you chunk, summarize, or compact the context."
   - **Audit:** the per-comment passes are chunk-safe, the Judge read summaries, and intent → action was a database join.
   - **Fix:** tag locally, then reason over whole subjects. This adds four long-context tasks:
     - L1 Prediction Ledger
     - L2 never-fixed list and ghost topics
     - L3 consensus flips
     - L4 AI switching journeys
   - The Judge now reads raw history.
   - An ablation harness compares chunked, RAG and full-context results.
   - Full design: `docs/LONG_CONTEXT.md`.

### 1.3 Decisions made

| Topic | Decision |
|---|---|
| Data | `open-index/hacker-news` on Hugging Face (Parquet, monthly files) |
| Model | `subq-savant-1.4` via `https://api.subq.ai/v1` (OpenAI-compatible) |
| Passes | P0 Pack → P1 Discover → P2 Judge → P3 Rescore → Aggregate/Explorer → (human picks) → P4 Direct → Render |
| Gimmick | The P2 Judge reads the *entire history* in one context, **as raw story lines plus numeric tables, never summaries**, and decides races, entrants, entry dates, time scales, eras and pacing |
| Long context | **Tag locally, reason over whole subjects.** Split by subject, never by time. No summaries feed any reasoning step. L1–L4 are the showcase, and the ablation harness proves it (`docs/LONG_CONTEXT.md`) |
| Counting | P3 returns **comment IDs with a stance**, so every number is traceable and can be binned at any time scale |
| Output first | Static multi-scale chart gallery ("Explorer") + `FINDINGS.md`; Gio picks what to animate |
| Politics | Counted in the topic mix only. No entities, sentiment, races, captions or findings |
| Privacy | No usernames in prompts, outputs or videos. No profiling of individual users. AI Pulse counts distinct *people* via salted hashes, published as aggregates only with k ≥ 20 (`docs/AI_PULSE.md` §5) |
| AI Pulse | A separate fixed-schema "AI Ledger" call on the same cached window prefix, right after P1, for windows from 2022-11 (the ChatGPT launch). It doesn't depend on the Judge |
| Proof | A real cost ledger shown next to an "Opus-equivalent" estimate, plus human-labeled accuracy checks |
| Timing | All Savant-heavy passes finish **before the free period ends** |

---

## 2. Goals and non-goals

**Goals**

- **G1.** Read the full archive at least twice (P1 and P3) in large windows, keeping threads intact so sarcasm and replies are read in context.
- **G2.** Have the model choose the races, entrants, entry dates, time scales, eras and pacing. This is the gimmick.
- **G3.** Produce multi-scale static outputs with an interestingness ranking, so Gio can choose what to animate.
- **G4.** Run a topic-mix analysis (hacking/startups vs. other curiosity vs. off-topic) over time, measured by both submissions and attention.
- **G5.** Write `FINDINGS.md` with surprising, evidence-backed discoveries.
- **G6.** Produce 3–6 polished race videos, plus an interactive web version where you can click through to the evidence comments.
- **G7.** Make it a reproducible public repo, with a cost ledger and a "cost receipt".
- **G8.** Build **AI Pulse**: weekly self-reported usage, sentiment, praise, switching intent and completed switches, lock-in, and intent → action conversion for AI providers and models, 2020 → 2026 (`docs/AI_PULSE.md`).
- **G9.** Meet the judges' golden rule. The core findings come from tasks that **break if chunked, summarized or compacted** (L1–L4), and a measured ablation shows it (`docs/LONG_CONTEXT.md`).

**Non-goals**

- Any political analysis.
- Per-user analysis that is shown or published. The only exception is AI Pulse's salted-hash aggregates (k ≥ 20); nothing per-user is ever displayed.
- Sentiment races about individual people.
- Real-time updating.
- A general HN search engine.

---

## 3. Data

Source: <https://huggingface.co/datasets/open-index/hacker-news>. The facts below come from the dataset card (retrieved early Dec 2026). **Verify them on download**, because the card has some inconsistent counts.

### Layout

- Monthly files: `data/YYYY/YYYY-MM.parquet`, sorted by `id`, zstd-compressed.
- Live blocks: `today/YYYY/MM/DD/HH/MM.parquet`, one per 5-minute poll. **Skip these.**
- Per-month row counts are in `stats.csv`.

### Size

- About **12.4 GB** in total.
- About 49.4M items: ~43.1M comments, ~6.27M stories, ~18K jobs, ~2.3K polls and ~16K poll options.

### Schema

| Column | Type | Notes |
|---|---|---|
| `id` | uint32 | |
| `deleted` | uint8 | 0 or 1 |
| `type` | int8 | 1 = story, 2 = comment, 3 = poll, 4 = pollopt, 5 = job |
| `by` | string | Reserved word in DuckDB, so quote it as `"by"` |
| `time` | timestamp[ms, UTC] | |
| `text` | string | HTML |
| `dead` | uint8 | 0 or 1 |
| `parent` | uint32 | |
| `poll` | uint32 | |
| `kids` | list<uint32> | Ordered |
| `url` | string | |
| `score` | int32 | |
| `title` | string | |
| `parts` | list<uint32> | |
| `descendants` | int32 | |
| `words` | list<string> | |

- **Deleted items** keep their `id` and `deleted` flag, but most other fields are empty.

### License and attribution

The dataset is ODC-By, and the HN content comes from Y Combinator. Credit both in the README, in the Explorer footer and on the video end card.

### Download

- Use `huggingface_hub.snapshot_download(repo_id="open-index/hacker-news", repo_type="dataset", allow_patterns=["data/*", "stats.csv"], local_dir="data/raw")` with `hf_transfer` enabled.
- The download is resumable.
- DuckDB can also read the files directly via `hf://`. That's useful for quick checks, but download the data for the actual passes.

### Cutoff

Use complete months only: **2006-10 through 2026-11**. Record the cutoff in every output.

### Disk

- Raw data: ~12.4 GB.
- Packed windows: about 20 GB as plain text, so store them zstd-compressed.
- Outputs on top of that.
- **Aim for ≥ 60 GB free.**

---

## 4. Savant API — facts and constants

From `docs.subq.ai` and the press coverage. **Re-verify anything critical with a live test call.**

### Connection

- **Base URL:** `https://api.subq.ai/v1`
- **Auth:** `Authorization: Bearer $SUBQ_API_KEY`
- **SDK:** the OpenAI SDK works by changing `base_url`.
- **Model ID:** `subq-savant-1.4`
- **Key:** stored in `.env` at the repo root. Check the variable name without printing its value.

### Context and output

- The context window is **4M tokens**, and **input and output share it**. Aggregators list 4,194,304.
- If input plus `max_tokens` exceeds the window, the API returns `400 context_length_exceeded`.
- Send **`max_tokens`**, not `max_completion_tokens`.
- `max_tokens` includes **reasoning tokens**. If the cap is hit, `finish_reason` is `"length"` and **`content` can be null**. Set generous caps.

### Request options

- **`reasoning_effort`:** `low`, `high` (the default) or `max`. Sending `none` returns an error.
- **`response_format`:** JSON Schema structured outputs. Use this for every pass.
- **Temperature** is fixed at 1, so expect run-to-run variance.
- **Streaming:** supported. A stream that ends without `data: [DONE]` counts as **failed**.

### Usage reporting

The response includes these fields:

- `usage.prompt_tokens`
- `usage.completion_tokens` (includes reasoning)
- `usage.prompt_tokens_details.cached_tokens`
- `usage.completion_tokens_details.reasoning_tokens`

### Caching

- Caching is automatic: an unchanged **prefix** is cached and billed at the cached rate.
- The docs don't state a TTL or a session/affinity header, so **measure `cached_tokens` empirically.**

### Errors

| Code | Handling |
|---|---|
| `429 rate_limit_exceeded`, `429 model_rejected_request` | Back off and retry |
| 502, 503, 504, 529 | Retry |
| 400, 401, 402, 403, 404 | Don't retry |

- No batch API is documented.

### Latency

Per the press coverage, median time to first token is about **45s at 4M uncached** and about **10s at 1M**.

### Pricing

| | Input | Cached input | Output |
|---|---|---|---|
| Savant (per M tokens) | $0.10 | $0.01 | $0.50 |
| Opus 5.5 (per M tokens, comparison only) | $4.00 | $0.20 (cache read) | $20.00 |

- Opus 5.5 also charges $5/M for cache writes, has a 1M context and a 128K max output.
- **Free through Sunday** under the contest.

### Fallback channel

The Vercel AI Gateway is also free under the contest:

- **Base URL:** `https://ai-gateway.vercel.sh/v1`
- **Model:** `subquadratic/subq-savant-1.4`
- **Key:** a separate gateway key

Use it only if the direct API's rate limits become the bottleneck.

---

## 5. Pipeline

```
raw parquet
  └─ P0 Pack ───────────► windows/wNNNN.txt.zst + manifest.parquet
       └─ P1 Discover ──► p1/wNNNN.json   (labels, entities, sentiment, moments, prediction/retrospective/complaint tags — NO digests)
       │    └─ AI Ledger (same cached prefix, windows ≥ 2022-11) ► ai/wNNNN_sK.json
       │         └─ L4 Journeys (split by PERSON, full 2022-11→2026-12 history per context) ► AI Pulse aggregates (k≥20)
            └─ P2 Judge (RAW: every story ≥ score T + numeric tables) ► catalog.json (entities, races, scales, eras, hypotheses, L-subjects)
                 ├─ L1 Prediction Ledger / L2 Never-fixed + Ghosts / L3 Flips (split by SUBJECT, full history per context)
                 │    └─ Ablation harness: chunked vs RAG vs full context ► reports/ablation.md
                 └─ P3 Rescore ► p3/<race>/wNNNN.json  (comment IDs + stance per entrant)
                      └─ Aggregate ► series/*.parquet  (any time scale) + interestingness
                           └─ Explorer (static gallery) + FINDINGS.md
                                └─ Gio picks → picks.yaml
                                     └─ P4 Direct ► scripts/<race>.json (pacing, captions, quotes)
                                          └─ Render ► videos/*.mp4 + web player
```

### 5.1 P0 — Pack (no LLM)

**Filtering**
- Drop rows where `deleted=1` or `dead=1`.
- Keep stories (1) and comments (2).
- Count jobs and polls, but don't pack them.

**Text cleaning**
- HTML to plain text: unescape entities and turn `<p>` into newlines.
- Links: keep the visible text plus the domain.
- `<pre><code>`: keep it, but trim blocks over ~40 lines to their first and last lines plus `[… N lines of code elided]`.
- Cap any single comment at ~1,500 tokens, with an elision marker.

**Threads**
- Resolve each comment's `root_id` (its story) by walking `parent`.
- Order each thread as the story first, then comments in tree order.

**Windows**
- Sort stories by story time, then greedily pack **whole threads** until each window reaches **~3.4M estimated tokens** (configurable).
- Leave room for instructions and ~500K of output: input plus `max_tokens` must stay ≤ 4M.
- **Mega-threads** larger than a window get their own window, or are split by subtree with the story header repeated.
- Windows therefore **span variable amounts of calendar time**: months in 2007, a few days in 2025. That is intended.
- Stories with no comments are still included as one line each (title plus domain). They're cheap, and the topic mix needs them.

**Format** (token-lean, every item addressable by ID, **no usernames**):

```
#S 15886238 | 2017-12-07 | pts 812 | cmts 643 | bitcoin.org | Bitcoin hits $15,000
#C 15886301 ^15886238 | <clean text>
#C 15886355 ^15886301 | <clean text>
```

- `^` marks the parent ID.
- Ask HN, Show HN and Launch HN are formats, not topics. Keep the title prefix and record the format separately.

**Token estimates**
- Use `tiktoken` `o200k_base` as a proxy.
- **Calibrate on the first real calls** using `usage.prompt_tokens`, then store the ratio.
- Re-pack if the estimate is off by more than 5%.

**Outputs**
- `data/windows/wNNNN.txt.zst`
- `data/windows/manifest.parquet`, with columns: `window_id`, `story_time_min/max`, `comment_time_p5/p50/p95`, `n_stories`, `n_comments`, `est_tokens`, `real_tokens`
- `data/windows/ids/wNNNN.parquet`: a map from id to (type, time, root_id), used for validation
- `reports/pack_stats.md`: tokens, items and windows per year, **plus Judge-input token counts for story-score thresholds T** (e.g. ≥50, 100, 200, 300, 500)

### 5.2 P1 — Discover (one call per window)

**Prompt layout:** a short system prompt, then the user message as **`[WINDOW TEXT] + [INSTRUCTIONS]`**.

Put the window first and keep it **byte-identical** across passes, so later passes reuse the cached prefix.

**Output (JSON Schema):**

- `window_id`
- `story_labels`: `[{story_id, bucket, subtopic}]` for **every** story in the window. Buckets are in §6.
- `entities`: up to ~300 entities that are **not political**. Each entity has:
  - `name`, `aliases_seen`
  - `kind`: one of language, framework, library, database, company, product, platform, crypto_asset, ai_model, hardware, concept, other
  - `mentions_approx`
  - `sentiment {pos, neg, neutral, net}`
  - `evidence_ids` (up to 3 comment IDs)
  - `note`
- `newcomers`: entities that look new or are surging in this window.
- `moments`: up to 10 notable non-political events, each with `evidence_ids`.
- `bucket_share`: the approximate share of comments per bucket.
- `predictions`, `retrospectives` and `complaints`: comment-level tags that feed L1–L3. The schema is in `docs/LONG_CONTEXT.md` §4.
- **No `digest`.** It was removed because no reasoning step may consume prose summaries (`docs/LONG_CONTEXT.md` §3).

**Rules**
- Skip entity extraction and sentiment for C1 stories (§6). Only label them.
- **No sentiment scoring of individual people.**
- `reasoning_effort`: pilot `low` vs. `high` and pick by quality per minute.

**Validation**
- The output must pass the schema.
- Every `evidence_id` must exist in that window. Drop or flag any that don't.
- At least **98%** of the window's stories must have a label. Fill gaps with a small follow-up call on the same cached prefix.

### 5.3 P2 — The Judge (the long-context showpiece)

**Input (raw, no summaries; see `docs/LONG_CONTEXT.md` §6), budget ≤3.4M tokens:**
1. **Every story with score ≥ T** from 2006 to 2026, one line each: `date | points | comments | domain | title`. Pick T from the P0 threshold stats so this is roughly 2.5–3M tokens.
2. P1's merged entity table, as deterministic monthly counts and sentiment numbers.
3. Bucket shares.

"The whole history of HN in one context, raw" is the headline.

**Additional output:** the 40–80 subjects for L1–L3, each split into sub-questions if large.

**Output: `catalog.json`**

- `canonical_entities`:
  - `id`, `name`, `aliases`, `kind`
  - `disambiguation`, e.g. "Go = the programming language; ignore the verb", or "Rust = the language, not corrosion"
- `eras`: the Judge's own **sections** of HN history, each with a name, start/end dates and a one-line description.
- `races`: aim for **20–40 candidates**. Each race has:
  - `race_id`, `title`, `question`
  - `entrants`: canonical entity IDs
  - `metric`: one of
    - `cumulative_mentions` (classic medal-table style, only ever goes up)
    - `share_of_voice` (rolling share within the race)
    - `per_10k_comments` (adjusts for HN's growth)
    - `net_sentiment`
  - `time_scales`: `[{name, start, end, granularity: day|week|month|quarter|year, rationale}]`. Include at least an all-time view and the Judge's zoomed views (eras, specific years, specific weeks).
  - `entry_rule`: when each entrant appears.
  - `pacing_hints`: periods to slow down for (overtakes, crashes) and stretches to speed through.
  - `why_interesting`, `expected_surprises`
- `hypotheses`: surprising claims to **verify** in P3, each with the window IDs that support it.

**Settings:** `reasoning_effort: max`. Optionally run the Judge **3 times** and keep races that appear in at least 2 runs, to cope with temperature-1 variance.

**Checkpoint:** Gio reviews and edits `catalog.json` before P3.

### 5.4 P3 — Rescore (one call per window × race, on the cached prefix)

**Layout:** the same byte-identical `[WINDOW TEXT]` as P1, then the race-specific instructions. That covers the canonical entrants, their disambiguation rules and the stance definition.

The first race per window pays the uncached rate. **Every further race on that window pays the cached rate.**

**Output:**

```json
{"race_id":"js_frameworks","window_id":"w0731",
 "entrants":{"react":[[34512211,"+"],[34512378,"0"]], "vue":[[34519920,"-"]]},
 "story_ids":{"react":[34511902]},
 "hypothesis_checks":[{"id":"h07","verdict":"supports|contradicts|n/a","evidence_ids":[...]}]}
```

- Stance is `+`, `-` or `0`, meaning how this comment feels about the entrant.
- **Every count is a list of comment IDs**, so each data point is auditable. We have each ID's exact timestamp, so we can bin **at any granularity** afterward. That's how multi-scale works without re-reading.
- Expect large outputs on hot topics, on the order of tens of thousands of tokens per call. Set `max_tokens` accordingly, and split a race across two calls if it gets truncated.
- Run races in **priority order** (Judge interest plus Gio's edits), so the best ones finish first if time or rate limits bite.

**Validation**
- Every ID must exist in the window.
- Each comment–entrant pair must be unique.
- Keyword cross-check (§8).

### 5.5 Aggregate

**Inputs:** P3 IDs joined to timestamps, binned per scale.

**Metrics** per entrant per period:

- `mentions`
- `cumulative_mentions`
- `share_of_voice`
- `per_10k_comments`, where the denominator is all comments in the period, taken from the raw data
- `net_sentiment = (pos − neg) / (pos + neg + neutral)`, with Bayesian smoothing so small counts don't swing wildly
- `pos_share` and `neg_share`

**Entry:** an entrant enters at its first period above a minimum-count threshold, or at the Judge's entry date if one is given.

**Interestingness** per race × scale, as a weighted z-score combination of:

- lead changes
- pairwise overtakes in the top N
- a newcomer reaching the top 3
- rank volatility
- sentiment swing of the leaders
- change in concentration (HHI)
- the biggest single-period jump
- a Judge score: Savant rates the summary stats 1–10 and gives a reason

**Deterministic anomaly scan** (cheap, no LLM; this feeds findings):

- **Earliest mentions:** "HN's first comment mentioning X", found by DuckDB keyword search on canonical aliases, checked for disambiguation.
- Largest share jumps.
- Sentiment flips.
- Entities that peaked early, then faded.

**Outputs:** `data/series/<race>/<scale>.parquet` and `data/series/interestingness.parquet`.

### 5.6 Explorer (static gallery for picking)

This is a static site, built with plain HTML plus D3 or Observable Plot from JSON. It has these sections:

1. **Races:** every race × time scale as a card, sorted by interestingness. Each card shows:
   - a small multiple of share over time with a sentiment ribbon
   - key stats
   - `why_interesting`
   - top moments, linked to the evidence items on `news.ycombinator.com/item?id=...`
2. **Eras / sections:** the Judge's eras, with what dominated in each.
3. **What is HN about?** The topic mix in §6.
4. **Findings:** the verified surprises (§7).
5. **Labeling page:** a keyboard-driven page for Gio's validation labels (§8).

**Picking:** Gio marks picks in `picks.yaml` (race, scale, metric, format).

### 5.7 P4 — Director (per picked race × scale)

**Input:** the series, top evidence comments around key moments (pulled text), and the eras.

**Output: a script JSON**

- Title card and subtitle.
- **Timeline segments with speed multipliers**: slow at overtakes, fast through flat stretches.
- `captions`: `[{t, text (≤12 words), evidence_ids}]`
- Short quote pop-ups: **≤20 words**, linked to the item, **no usernames**, credited as "HN comment, Dec 2017".
- End card text and a thumbnail moment.

**Tone:** punchy, neutral and playful. No politics, and no mocking of individuals.

### 5.8 Render

**Web player:** a D3 bar chart race driven by the series plus the script.

- **Bar length** is the metric.
- **Bar color** is net sentiment, on a diverging, colorblind-safe palette.
- A date ticker and an era band along the bottom.
- Caption overlay and quote pop-ups.
- Entrants slide in on their entry dates, with smooth interpolation between periods.

**Video:** Playwright (headless Chromium) with deterministic frame stepping.

- Set the time via JS and take a screenshot per frame at 30 fps, then encode with ffmpeg H.264.
- Formats: **1920×1080** and **1080×1080**, optionally **1080×1920**.
- Target 45–90s per race.
- Music is optional and chosen by Gio.

**End card:** "Every HN story & comment since 2006 (~49M items) read by SubQ Savant · X B tokens · $Y (Opus-equivalent ≈ $Z) · #BuiltWithSavant · data: open-index/hacker-news (ODC-By)".

---

## 6. Topic mix — "What is HN actually about?"

These buckets are fixed so that P1 labels stay consistent. They're derived from HN's guidelines: **on-topic** is "anything that good hackers would find interesting… anything that gratifies one's intellectual curiosity"; **off-topic** is "most stories about politics, or crime, or sports… if they'd cover it on TV news, it's probably off-topic."

### A — Hacking & startups (core)

| Code | Subtopic |
|---|---|
| A1 | Programming and software engineering |
| A2 | AI/ML |
| A3 | Infrastructure, cloud, devops and databases |
| A4 | Security and privacy (technical) |
| A5 | Hardware, electronics and embedded |
| A6 | Web, mobile and design/UX |
| A7 | Open source and dev tools |
| A8 | Startups, VC and the business of tech |
| A9 | Tech companies and products |
| A10 | Crypto and blockchain |
| A11 | Careers and work in tech |

### B — Other intellectual curiosity (on-topic, not hacking)

| Code | Subtopic |
|---|---|
| B1 | Science |
| B2 | Math |
| B3 | Space |
| B4 | Health, medicine and biology |
| B5 | History |
| B6 | Economics and finance (non-political) |
| B7 | Culture, books, arts and language |
| B8 | Philosophy and psychology |
| B9 | Energy and engineering (non-political) |
| B10 | Other curiosity |

### C — Off-topic / general

| Code | Subtopic | Handling |
|---|---|---|
| C1 | Politics, government, elections and policy, **including tech policy and regulation** | **Count only.** Never extracted, scored, raced, captioned or written up |
| C2 | General news, crime and disasters | Counted |
| C3 | Sports, celebrity and entertainment gossip | Counted |
| C4 | Unclear | Counted |

Also tag a **meta** flag for stories about HN itself.

### Measures (per month and per year)

- Share of **submissions** per bucket.
- Share of **attention** per bucket: comments, and separately points.
- A vs. B vs. C over time, as a stacked area chart (all-time and per era).
- Attention per story by bucket. Does off-topic content attract more or less discussion?
- **Headline answer:** "X% hacking & startups, Y% other curiosity, Z% off-topic", and how that changed by era.

---

## 7. Findings (the surprise)

The sources, in priority order:

1. **The long-context tasks:**
   - L1: HN's best and worst calls
   - L2: never-fixed issues and ghost topics
   - L3: consensus flips
   - L4: AI switching journeys
2. **Judge hypotheses**, verified in P3.
3. **The deterministic anomaly scan** (§5.5).
4. **Topic-mix shifts** (§6).

Each finding in `FINDINGS.md` has:
- a one-line claim
- a chart reference
- 2–3 evidence links
- a confidence rating
- "how we checked"

Rank them by surprise times confidence. **No politics.**

---

## 8. Quality and validation

**Calibration and agreement**

- **Tokenizer calibration:** compare estimated vs. real `prompt_tokens`.
- **Human labels (Gio, ~30 minutes):**
  - 200 comments for sentiment toward a named entrant.
  - 200 stories for their bucket label.
  - Report accuracy and Cohen's kappa in the README.
- **Keyword cross-check:** compare alias-regex counts in DuckDB with P3 mention counts, per entrant and per month.
  - Expect high correlation for unambiguous names.
  - Divergence on ambiguous names (Go, Rust, Swift, Apple) shows the disambiguation working. Show that in the README.

**Integrity and stability**

- **Evidence integrity:** every cited ID exists. Spot-check 50 captions or quotes against their sources.
- **Stability:** re-run P1 on 5 windows and P3 on 2 race × window pairs, and report the variance.
- **Ablation (the long-context proof):** compare chunked, vector RAG, full context and (for L4) the deterministic join on gold sets. See `docs/LONG_CONTEXT.md` §7.

---

## 9. Harness requirements

### Stack

- Python 3.12 managed with `uv`.
- Libraries: `duckdb`, `pyarrow`, `polars` (optional), `openai`, `tiktoken`, `pydantic`, `tenacity`, `typer` and `rich`.
- Rendering: Playwright (Python) plus `ffmpeg`.
- Charts: plain HTML/JS with D3 or Observable Plot from a CDN.

### CLI (`hns`)

| Command | Purpose |
|---|---|
| `hns download` | Fetch the raw Parquet files |
| `hns pack [--year Y]` | Build the windows |
| `hns stats` | Pack statistics |
| `hns run p1 [--windows a-b] [--year Y] [--concurrency N] [--dry-run]` | Run Discover |
| `hns run ai [--from 2022-11] [--with-p1]` | Run the AI Ledger. `--with-p1` chains it right after each window's P1 call to hit the cache |
| `hns ai-pulse` | Build the AI Pulse metrics, hashed-author aggregates (k ≥ 20) and charts |
| `hns run p2 [--runs 3] [--min-score T]` | Run the Judge on raw story lines plus numeric tables |
| `hns run l1\|l2\|l3 [--subject S]` | Run the long-context subject tasks (`docs/LONG_CONTEXT.md` §5) |
| `hns run l4 [--shard K]` | Run AI switching journeys, split by person |
| `hns ablate --task l1\|l2\|l4 [--arms chunked,rag,full,join]` | Run the ablation harness and write `reports/ablation.md` |
| `hns run p3 [--race R] [--priority-top K]` | Run Rescore |
| `hns aggregate`, `hns explorer`, `hns findings` | Build the series, gallery and findings |
| `hns run p4 --picks picks.yaml` | Run the Director |
| `hns render --race R --scale S --format 16x9` | Render a video |
| `hns status` | Progress per pass |
| `hns cost` | The ledger: tokens, cached, reasoning, list-price $, Opus-equivalent $ |

### Runner

- Async, with bounded and **adaptive concurrency**: ramp up until you see 429s, then hold.
- Exponential backoff with jitter. Honor `Retry-After` if it's present.
- A circuit breaker for repeated failures.
- **Idempotent and resumable:** write to a temp file and rename atomically, and skip outputs that already exist and are valid.
- **Streaming**, with long client timeouts (≥30 min).
- On `finish_reason=length`, retry with a higher `max_tokens` or split the call.

### Ledger

`runs/ledger.jsonl`, one line per call: pass, window, race, `prompt_tokens`, `cached_tokens`, `completion_tokens`, `reasoning_tokens`, latency, TTFT, `finish_reason`, list cost, Opus-equivalent cost, `prompt_hash`, `schema_version`.

### Guardrails

- A `--dry-run` estimate before any full pass. **Wait for Gio's go-ahead before every full pass.**
- A list-price budget cap that stops the run if the free period has ended.
- Never print or log the API key.

### Mac specifics

The machine is an Intel MacBook Pro 16. Wrap long runs in `caffeinate -dimsu` so it doesn't sleep.

### Tests

- The packer: HTML cleaning, thread assembly, window sizing.
- Schema validation.
- The aggregation math.
- A golden test on `data/2006/2006-10.parquet`.

### Repo hygiene

- `.env` and `data/` are git-ignored.
- Commit a small sample (one month, plus a few window outputs) so others can reproduce the flow.

---

## 10. Cost and throughput (estimates — recompute after P0)

These numbers assume ~5B tokens of packed text, ~1,400–1,500 windows, and 6–10 races in P3.

| Pass | Tokens (approx.) | Savant list price | Opus-equivalent* |
|---|---|---|---|
| P1 Discover | 5B in, ~45M out | ~$520 | ~$21,000 |
| P2 Judge (×3) | ~10M in, <1M out | ~$1–2 | Can't fit (>1M) |
| P3 Rescore (6 races) | 5B uncached + 25B cached in, ~100–200M out | ~$800–850 | ~$27,000+ |
| AI Ledger (2020-01 → 2026-11) | ~4.7B in (mostly cached), ~250M out | ~$170–400 | ~$15,400 |
| L1–L4 and ablations | Under 1B in total, mostly ≤3.4M contexts | ~$50–135 | Can't fit (>1M per context) |
| **Total** | | **~$1.6–2.0K list (≈ $0 if run during the free period)** | **≈ $63K+, and the long-context tasks can't run at all** |

\*Opus is priced as if it could hold the context. It can't, because its window is 1M and its max output is 128K.

**Throughput:** one full read of 5B tokens in 24h needs ~3.5M tokens/min, and in 48h ~1.7M tokens/min. Probe the rate limit in Phase 0.

---

## 11. Constraints (must follow)

- **Politics (C1):** count only. It never goes into entity extraction, sentiment, races, captions, quotes or findings.
- **People:** no usernames anywhere, no published per-user stats, and no sentiment races about individuals.
  - AI Pulse may count distinct authors via `HMAC-SHA256(HNS_SALT, by)` for aggregates only, and every published cell needs ≥ 20 authors.
  - The hash ↔ comment table stays in `data/`.
  - L4 journeys are the only prompts that may contain pseudonymous tags (`@u_<8 hex of the HMAC>`), and never usernames. Per-author journey outputs stay in `data/`.
- **Reasoning inputs:** no prose summaries ever feed a reasoning step (Judge, L1–L4, P4). Use raw text or deterministic tables only.
- **Quotes:** ≤20 words, linked to the item, and never political.
- **Attribution:** credit open-index/hacker-news (ODC-By) and Y Combinator / HN.
- **Public repo:** it will be public, so never commit `.env`, keys, or the full data or windows.
- **Full passes:** each needs Gio's go-ahead (a pilot does not).

---

## 12. Open questions for Gio

1. What is the exact free-period cutoff (date, time, timezone), and what are the rate limits on our key? Check the rules page and the console.
2. Do the rules allow one entry or several? Must the repo be public at submission?
3. Do we keep "Orange Site Olympics" as the public name?
4. Should the videos have music or a voiceover?
5. Which races get animated? Decide after the Explorer is built.

# hn-hindsight (formerly hackernews-sweep) — Plan

Read `docs/SPEC.md` first. All times are **JST** (Gio is in Tokyo).

## Hard dates

| What | When (JST) |
|---|---|
| Plan written | Thu Dec 10, ~10:30 |
| **Savant free period ends** | "Through Sunday" (Dec 13). Exact time **TBC** from the rules. Assume the end of Sunday PT = **Mon Dec 14, 16:59 JST**. **Target: all Savant-heavy work finished by Sun Dec 13, 23:59 JST** (~17h buffer) |
| **Contest deadline** | Dec 15, 11:59pm PT = **Wed Dec 16, 16:59 JST** |

**Critical path:** download → pack → P1 pilot → **full P1** → Judge → **P3** (in priority order).

Build everything else (Explorer, renderer, README) **in parallel** while the long passes run.

## Checkpoints

**CHECKPOINT (Gio)** means stop, show Gio the result, and wait for a go-ahead. Every full pass needs one, because each is billions of tokens.

---

## Phase 0 — Setup and smoke tests (Thu, ~2h)

**Repo setup**
- [x] `git init`, a `uv` project, the folder layout below, `README.md` stub.
- [x] Check that `.gitignore` covers `.env`, `data/`, `runs/` and `videos/`.
- [x] Check that free disk space is ≥ 60 GB. (93 GB free.)

**Data**
- [x] **Start the download in the background now.** Use `snapshot_download`, `allow_patterns=["data/*","stats.csv"]` and `hf_transfer`. Skip `today/`. (Used `hf_xet`, which replaced `hf_transfer`. 239 files, 12 GB, 21 min.)
- [x] **Data gap:** the HF dataset stops on 2026-08-22. Backfill 2026-08-23 → 2026-11-30 (see `reports/api_probe.md`, "Data gap"). *Done Dec 11 16:10 via the official HN API (Gio's choice): 1.45M items, Aug 22 → Dec 10 23:32 UTC, in `data/raw/hnapi/months/`.*

**API**
- [x] Load `.env`. Check the key's variable name **without printing the value**.
- [x] Add `HNS_SALT`, a random 32-byte hex value, to `.env` for AI Pulse author hashing. Never print or commit it.
- [x] Hit `/v1/models`, then make one tiny chat call.
- [x] Confirm that `response_format` with a JSON Schema works.
- [x] Confirm that `reasoning_effort` (`low`, `high`, `max`) is accepted.
- [x] Confirm the `usage` fields come back, including `cached_tokens` and `reasoning_tokens`.
- [x] **Caching probe:** send the same ~200K-token prefix twice with different suffixes, and record `cached_tokens` and the time gap. (Needs the window as its own user message plus `prompt_cache_key`. Still a cache hit after 15 min; 30 min wasn't measured because the Mac went to sleep.)
- [x] **Rate-limit probe:** ramp concurrency 1 → 4 → 8 → 16 on mid-size calls (~200K tokens). Record the 429 behavior and the sustained tokens per minute.
- [x] Write `reports/api_probe.md` with the findings.

**Gate:** the API, structured outputs and usage reporting all work, and the download is running.

---

## Phase 1 — Pack (Thu)

**Inspect**
- [x] Inspect the schema with DuckDB, and count items per type per year. (49,324,111 items, no duplicate ids: 6.24M stories, 43.05M comments, 2,261 polls, 15,878 poll options, 18,211 jobs.)
- [x] Compare the counts against `stats.csv` and the dataset card, and note any differences. (Every month matches `stats.csv`. In 2023–25, only 134 of 10.6M comments arrive more than 2 months after their story's month.)

**Build the packer**
- [x] HTML cleaner (unit tests). (`src/hns/clean.py`, 11 tests.)
- [x] `root_id` resolution. (Pointer jumping in DuckDB: 49.3M items in 24 s, 7 rounds. No separate unit test; the golden test and the convergence check cover it.)
- [x] Tree-ordered threads. (Follows HN's `kids` order. Removed comments are hidden, but their live replies are kept.)
- [x] Mega-thread handling. (Split by top-level subtree, with the story header repeated.)
- [x] Greedy window packer at ~3.4M estimated tokens, storing windows as `wNNNN.txt.zst` with an ID map. (The target is configurable; regrouping takes ~10 s per month.)
- [x] `manifest.parquet`. (Includes each window's `sha256`, to check the text stays byte-identical across passes.)
- [x] `reports/pack_stats.md`: tokens, items and windows per year. (Pack `ai-500k`: 2,436 windows, 1.218B Savant tokens for 2022-11 → 2026-08-21.)
- [x] Judge-input threshold stats: token counts of `date | points | comments | domain | title` lines for stories with score ≥ 50, 100, 200, 300 and 500 (`docs/LONG_CONTEXT.md` §6).
- [x] Golden test on `data/2006/2006-10.parquet`. (`tests/test_golden.py`, byte-for-byte.)

**Calibrate**
- [x] Send 2–3 real windows and compare `usage.prompt_tokens` with the tiktoken estimate. (14 windows: our estimate ÷ Savant's count = 0.980.)
- [x] Store the ratio, and re-pack if it's off by more than 5%. (Within 5%, so no re-pack. `real_tokens` is written back into the manifest.)
- [x] **Throughput probe at full size:** one ~3.4M-token call. Record TTFT, total time and output speed. (Compared 3.4M, 4 × 1M and 9 × 500K: 0.73M, 0.91M and 1.53M tokens/min. Chose 500K windows.)

**Estimate**
- [x] Recompute the cost and time estimates in `reports/estimate.md`, using real totals and the measured rate limits.

**CHECKPOINT (Gio):** pack stats, the estimate, and the proposed concurrency.

---

## Phase 2 — P1 pilot (Thu night → Fri morning)

**Prompt**
- [x] Write P1 prompt v1 and its JSON Schema (SPEC §5.2), using the topic buckets from SPEC §6. *(`p1.v1`; the full-window P1 was then dropped, see the progress log.)*
- [x] **Include the `predictions`, `retrospectives` and `complaints` tags and drop `digest`** (`docs/LONG_CONTEXT.md` §4). This must land before the full P1 run, or HN needs another full read.
- [x] Add golden eval examples for each new tag. *(`hns eval p1`: 15/15 at `low`.)*
- [x] Use the window-first layout, byte-identical, so it can be reused in P3.

**Pilot run**
- [ ] One window from each era: ~2007, 2010, 2013, 2016, 2019, 2022, 2025.
- [ ] Then **all of 2017**, which covers the crypto boom and gives a full year for a mini end-to-end test.
- [x] Compare `reasoning_effort` `low` vs. `high` on 2–3 windows: quality, time and output tokens. *(5 windows each: `high` is slower and not reliably better; `reports/pilot_p1.md`.)*

**Validators**
- [ ] Schema.
- [ ] Every evidence ID exists in its window.
- [ ] At least 98% of stories are labeled, with a cached follow-up call to fill gaps.
- [ ] C1 stories have no entities.
- [ ] No usernames.

**Mini end-to-end on 2017** (proves the idea early)
- [ ] A quick mini-Judge on 2017's raw story lines plus P1 count tables. No digests.

**Early long-context proof** (doesn't wait for P1)
- [ ] Pick one niche, non-political subject with a modest footprint (e.g. a programming language or database with a few thousand comments).
- [ ] Build its **full-history dossier with a DuckDB keyword scan over all of HN** (raw comments plus parents, ≤3.4M tokens).
- [ ] Run a first L1 (predictions → outcomes) and L2 (never-fixed) on it.
- [ ] Also run the **chunked arm** for the same subject, for an early "what chunking missed" example.
- [ ] A one-race P3, e.g. crypto assets.
- [ ] Aggregate, then a throwaway chart.

**AI Pulse pilot** (`docs/AI_PULSE.md` §9)
- [ ] Write the AI Ledger prompt and its short-key JSON Schema.
- [ ] Turn the 6 golden examples into eval tests.
- [ ] Run the AI Ledger on the Nov 2022 → Mar 2023 windows plus one 2025 window. Shard the output 2–3 ways on the cached prefix, and check that `cached_tokens` shows the cache hitting.
- [ ] Build the keyword pre-scan coverage check and the provider/surface/model alias table (Savant drafts it, Gio approves).
- [ ] Gio labels ~150 pilot comments, balanced across providers. Score each field: relation, sentiment, switch status, lock-in.
- [ ] Quick Steam chart (WASU) and switch matrix for the pilot months, with hashed authors and k ≥ 20.

**CHECKPOINT (Gio):** pilot outputs, the 2017 mini-race chart, and a recommended `reasoning_effort` and concurrency. Also the AI Ledger schema, alias table and pilot charts. **Go/no-go for the full P1 plus the AI Ledger.**

---

## Phase 3 — Full P1 (Fri → Sat)

**Run**
- [ ] Launch `hns run p1` over all windows under `caffeinate -dimsu`, with adaptive concurrency.
- [ ] For windows ≥ 2022-11, chain the **AI Ledger** call right after each window's P1 call (`--with-p1`) so it reuses the cached prefix. This is part of the critical path and must finish before the free cutoff.
- [ ] Monitor `hns status` and `hns cost`.
- [ ] Re-run invalid or truncated outputs.
- [ ] Switch on the Vercel AI Gateway fallback **only** if the rate limit is the bottleneck. Ask Gio first.

**Build in parallel** (using the pilot data)
- [ ] Aggregation code and metrics (SPEC §5.5).
- [ ] Explorer skeleton (SPEC §5.6).
- [ ] D3 race player prototype, plus the Playwright frame-export spike (SPEC §5.8).
- [ ] Topic-mix charts (SPEC §6). These can be built straight from the P1 `story_labels` as they arrive.
- [ ] AI Pulse metrics and charts (`docs/AI_PULSE.md` §6–7), updated as AI Ledger outputs arrive:
  - the Steam chart (WASU)
  - sentiment and praise
  - Gapminder bubbles
  - switching Sankey
  - intent → action funnel
  - unhappy-but-stuck
  - reasons heatmaps
  - launch markers detected from stories
- [ ] Long-context task runners and the ablation harness (`docs/LONG_CONTEXT.md` §5, §7):
  - subject dossier builder (split by subject, never by time)
  - person-shard builder for L4
  - the chunked, RAG (local `bge-small-en-v1.5` embeddings) and join arms
  - the gold-set labeling page

**Gate:** at least 99% of windows are complete and valid. List any failures in `reports/p1_failures.md`.

---

## Phase 4 — Judge (Sat)

**Prepare**
- [ ] Build the **raw** Judge input: every story with score ≥ T as one line each, plus P1's numeric entity table and the bucket shares. No digests (`docs/LONG_CONTEXT.md` §6).
- [ ] Check it's ≤3.4M tokens, and adjust T to fit.
- [ ] Also have the Judge output the **40–80 subjects for L1–L3**, with sub-question splits for large ones.

**Run**
- [ ] Run P2 three times with `reasoning_effort: max`.
- [ ] Reconcile into `catalog.json`, keeping races found in at least 2 of the 3 runs, and merging entities and eras.
- [ ] Render `reports/catalog_review.md`: races ranked by Judge interest, plus eras and hypotheses.

**CHECKPOINT (Gio):**
- Edit or approve the race list and the priority order.
- Remove anything political or general.
- Add any races Gio wants. Candidate ideas: JS frameworks, programming languages, databases, crypto, AI labs/models, Big Tech love/hate, editors, cloud providers, operating systems.

---

## Phase 5 — P3 Rescore (Sat → Sun) — must finish before the free cutoff

**Run**
- [ ] Run races in **priority order**, one call per window × race on the cached prefix.
- [ ] Add hypothesis checks to the calls where they're relevant.
- [ ] Watch `cached_tokens`. If the cache isn't hitting, investigate the prefix bytes and the timing between calls.
- [ ] Re-run truncated calls split in two.

**Validate and build**
- [ ] Validators: IDs exist, pairs are unique.
- [ ] Keyword cross-check report: `reports/keyword_crosscheck.md`.
- [ ] Aggregate all races at all scales: the Judge's scales plus the defaults (all-time by quarter, per era by month, per year by week, plus the Judge's zoom windows by day).
- [ ] Compute interestingness.
- [ ] Run the deterministic anomaly scan.

**Gate:** all Savant-heavy work is done by **Sun 23:59 JST** (or the confirmed cutoff). After that, only small calls are needed (P4, plus the remaining L tasks and ablations, which are cheap at list price).

---

## Phase 5b — Long-context tasks (Sat → Sun, running alongside P3)

See `docs/LONG_CONTEXT.md` §5.

**L4: AI switching journeys** (needs only the AI Ledger and hashes, not the Judge, so start it first)
- [ ] Build the person shards: each shard holds the full 2022-11→2026-12 AI history of a batch of authors, ≤3.4M tokens, tagged with pseudonyms only.
- [ ] Run it, and validate the evidence IDs and the plausibility of the state machine.
- [ ] Aggregate with k ≥ 20.

**L1, L2 and L3: one context per subject from the Judge's list**
- [ ] Build the subject dossiers from the P1 tags plus their parents.
- [ ] Run L1 (Prediction Ledger), L2 (never-fixed and ghost topics) and L3 (flips).
- [ ] L1 verdicts without in-context HN evidence → `model_knowledge`, excluded from headline stats.
- [ ] Cross-check the L3 flips against the P3 sentiment series.

**Gate:** outputs for all subjects and shards are valid. Results feed FINDINGS, the Explorer and the P4 captions.

---

## Phase 6 — Explorer, findings, validation (Sun)

- [ ] Build the Explorer: races × scales sorted by interestingness, an eras page, a "What is HN about?" page and a findings page.
- [ ] Add the **AI Pulse** section to the Explorer, with every point clickable through to its comments, and write `reports/ai_pulse_findings.md`. Check that every published cell has k ≥ 20 authors and that no usernames appear.
- [ ] Add the Explorer sections **Did HN call it?** (L1), **Never fixed** and **Ghost topics** (L2), **Flips** (L3) and **AI journeys** (L4).
- [ ] **Ablation:**
  - Gio and Claude Code build the gold sets: ~50 prediction→outcome pairs, ~30 issues, ~50 journeys.
  - Run the arms (chunked, RAG, full, join).
  - Write `reports/ablation.md` with the "what chunking missed" chart and 3 side-by-side examples.
- [ ] Write `FINDINGS.md`: verified surprises with evidence links and confidence, and nothing political.
- [ ] Topic-mix headline: "X% hacking & startups / Y% other curiosity / Z% off-topic", plus the change by era.
- [ ] **Gio labels:** 200 comments and 200 stories on the labeling page (~30 min). Compute accuracy and kappa.

**CHECKPOINT (Gio):** pick the races, scales and formats to animate in `picks.yaml`, aiming for 3–6. AI Pulse candidates are the Gapminder bubbles, the provider/model bar race, the switching flows and the WASU line race.

---

## Phase 7 — Director and render (Sun → Mon)

- [ ] Run P4 for each pick to get the script JSON: pacing segments, captions, quotes and end card.
- [ ] Polish the player:
  - sentiment colors on a colorblind-safe palette
  - era band
  - smooth interpolation and entry animations
  - quote pop-ups with no usernames
- [ ] Export with Playwright and ffmpeg: 1920×1080 and 1080×1080, optionally 1080×1920. Each video 45–90s.
- [ ] Add the end card with the real cost receipt (from `hns cost`) and the Opus-equivalent figure.

**CHECKPOINT (Gio):** review the videos and iterate.

---

## Phase 8 — Ship (Mon → Wed 16:59 JST)

**Repo and site**
- [ ] `README.md`:
  - the hook (a GIF of the best race)
  - what it is, and why it needs long context
  - the pipeline diagram
  - findings and the topic-mix answer
  - accuracy numbers
  - the cost receipt
  - how to reproduce it (sample data)
  - attribution
  - **the ablation table** (chunked vs. RAG vs. full context), placed near the top. It's the direct answer to the judges' golden rule
- [ ] `COST_RECEIPT.md`, generated from the ledger.
- [ ] Clean up the repo, check no secrets or full data are committed, and make it public.
- [ ] Deploy the Explorer as a static site (Vercel is on-brand).

**Demo and posts**
- [ ] A 2–3 minute demo walkthrough video, plus the race clips.
- [ ] Draft the X thread for Gio: a hook video, then one race per post, and finally the repo and demo links. Tag `@subquadratic` with #BuiltWithSavant #contest.
- [ ] Draft a Show HN post for Gio.
- [ ] **Gio posts the first race on Monday** (viral views need time), then one a day.
- [ ] **Gio submits the entry form** (the link is in the comments of the contest post on X) **before Wed Dec 16, 16:59 JST**.

---

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Rate limits cap throughput | Probe in Phase 0. Use priority ordering. Ask `@subquadratic` for a contest rate bump. Use the Vercel AI Gateway fallback (with Gio's OK). Sample low-priority years for P3 if needed |
| Free period ends earlier than assumed | Confirm the cutoff on day 1. Finish the heavy passes by Sun 23:59 JST. Use the budget cap |
| Long calls time out or streams drop | Streaming, ≥30 min timeouts, retries, and idempotent outputs |
| Output truncated (`finish_reason=length`, null content) | Generous `max_tokens`. Split races across calls. Keep input + `max_tokens` ≤ 4M |
| Noisy LLM counts | Counts are comment-ID based, with the keyword cross-check and human labels |
| Cache misses inflate cost after the free period | Byte-identical window prefixes. Measure `cached_tokens`. Run all races for a window close together in time |
| Mac sleeps mid-run | `caffeinate -dimsu` **can't stop sleep when the lid is closed on battery** (this happened on Dec 11, 00:03–07:30). Keep it plugged in with the lid open, or use `sudo pmset -a disablesleep 1` during runs. Resumable jobs |
| Disk fills | Compress windows with zstd. Check for ≥60 GB free in Phase 0 |
| Political content leaks into races or captions | Bucket C1 excluded in code, not just in prompts. A final grep or LLM check of captions before render |
| Judges see the races as "solvable with chunking" | Lead the README and demo with L1–L4 plus the measured ablation. The races are the hook, and the long-context tasks are the engine (`docs/LONG_CONTEXT.md`) |
| L1 verdicts come from the model's own world knowledge, not HN | Require in-context evidence IDs dated after the prediction. Mark the rest `model_knowledge` and keep them out of headline stats |

## Proposed repo layout

```
hackernews-sweep/
  CLAUDE.md
  docs/SPEC.md  docs/PLAN.md
  pyproject.toml  README.md  .gitignore  .env (never committed)
  src/hns/
    cli.py  config.py  download.py  pack.py  clean.py  tokens.py
    client.py      # Savant client: streaming, retries, adaptive concurrency, ledger
    schemas/       # pydantic models + JSON Schemas per pass (versioned)
    prompts/       # prompt templates per pass (versioned, hashed)
    passes/p1_discover.py p2_judge.py p3_rescore.py p4_direct.py
    aggregate.py  interest.py  anomalies.py  topicmix.py  findings.py
  web/explorer/   web/player/   web/label/
  scripts/render_video.py
  tests/
  reports/        # committed markdown reports
  sample/         # small committed sample for reproducibility
  data/ runs/ videos/   # git-ignored
```

## Progress log

Append dated entries here as phases complete: what was done, key numbers, and decisions.

- 2026-12-10 — Spec and plan written (handoff from claude.ai chat).
- 2026-12-10 — Added the AI Pulse module (`docs/AI_PULSE.md`): the AI Ledger chained after P1 for windows ≥ 2020-01, and hashed-author aggregates with k ≥ 20.
- 2026-12-11 00:15 JST — **Phase 0 done, except the data gap and the 15/30-min cache lifetime checks.** Full detail in `reports/api_probe.md`.
  - **Setup:** `uv` 0.13.13 came from Astral's installer, because Homebrew wanted to compile it from source on this Intel Mac. Python 3.12.16, `git init`, the `src/hns` package, and the `hns download | backfill | probe` commands.
  - **Client:** `src/hns/client.py` parses the SSE stream with `httpx` itself, so a stream with no `[DONE]` counts as failed. It retries with backoff and jitter and logs every attempt to the ledger.
  - **Caching layout (overrides SPEC §5.2):** system message + user(window) + user(instructions), plus `prompt_cache_key=<window_id>`. Window and instructions in one message gets 0 cache hits.
  - **Rate limits:** 10 concurrent requests and 5M input tokens/min, both confirmed with 429s. **Cached tokens count toward the 5M/min.** Time to first token varies from 4 to 117 s for the same ~200K-token call.
  - **Calibration:** our tiktoken o200k estimate ÷ Savant's count = 0.977.
  - **Archive size:** about 4.5B tokens through 2026-08-22 (rough). At the 5M/min ceiling, one full read takes at least 15.5 h. A full-window P3 per race does not fit in the free period.
  - **Data:** the HF dataset stops on 2026-08-22. The ClickHouse demo user allows only 60K rows per hour, so a backfill that way would take ~26 h.
  - Probe spend: $1.09 at list price.
- 2026-12-11 07:30 JST — The Mac went to sleep with the lid closed on battery (00:03–07:30). Nothing ran overnight. The cache probe confirmed a hit after 15 min.
- 2026-12-11 ~07:50 JST — **Gio's decisions:**
  - **Start small.** The AI window is **2022-11 → today**, starting at the ChatGPT launch and replacing 2020-01. `AI_PULSE.md` and `CLAUDE.md` are updated. *My reading, still to confirm: the first full P1 pass covers this window too (~1.5B tokens, ~8 h), and expands to the whole archive only if time allows.*
  - **Data gap:** backfill from the **official HN API through today**, with `hns hnapi`, covering ids 49,395,221 → 50,846,291 (maxitem on Dec 11). Output goes to `data/raw/hnapi/months/`, and the HF files are untouched. The ClickHouse playground route was dropped (60K rows/hour quota).
- 2026-12-10 (late) — Added `docs/LONG_CONTEXT.md` for the judges' golden rule:
  - new P1 tags, and `digest` removed
  - the Judge reads raw input
  - L1–L4 long-context tasks (split by subject or person, never by time)
  - an ablation harness
  - Phase 5b added
- 2026-12-11 ~08:10 JST — **HN API throughput is capped at ~45 items/s per client.** That held for HTTP/1.1 at 64 and 256 connections and HTTP/2 at 256 and 512 streams; extra concurrency only adds waiting time. Firebase range queries (`orderBy="$key"`) return 401 Permission denied. The backfill runs at 48 connections, about **9 h for 1.45M ids, finishing around 17:30 JST Dec 11**. It resumes in 20K-id chunks. The P1 pilot doesn't need it; only the last 3.5 months of the full AI-era P1 run do. Fallback if needed: the Algolia HN Search API (fast, but no dead items, `kids` or `descendants`).
- 2026-12-11 ~09:20 JST — **Phase 1 done** (`reports/estimate.md`, `reports/pack_stats.md`, `reports/judge_input_stats.md`).
  - **Packer:** `hns pack roots | threads | windows | stats | judge-stats`; 18 tests pass, including the byte-for-byte golden test on 2006-10.
  - **AI era:** 2,436 windows of 500K, 1.218B Savant tokens through 2026-08-21, about 1.32B with the backfill. Built in about 4 min (threads) plus 6 min (windows).
  - **Window size:** 500K windows with 9 calls in flight get through about twice as much per minute as 3.4M windows (1.53M vs 0.73M tokens/min). The pipelined runner should reach about 2.0–2.5M/min. **Estimated P1 for the AI era: ~9–11 h.**
  - **AI Ledger:** a keyword pre-scan shows 3–9% of comments mention AI, but threads with any mention hold 43–75% of the text. So the AI Ledger will read selected text (AI-titled threads, plus AI-mentioning comments with their parent and story title) instead of cached full windows.
  - **Judge list:** score ≥ 200 for the whole archive = 2.24M tokens; score ≥ 50 for the AI era = 1.54M.
  - At effort `low`, 9 of 14 probe windows returned topics with **no evidence IDs**. Cited IDs were 99% valid (238/240). The pilot must compare effort levels.
- 2026-12-11 ~13:30 JST — **Gio approved the Phase 1 checkpoint:**
  1. **500K windows, 9 calls in flight**, with a pipelined runner.
  2. **The AI Ledger reads selected text** (AI-titled threads in full, plus AI-mentioning comments with their parent and story title), not cached full windows. `AI_PULSE.md` §4 is updated.
  3. **The first full P1 run covers the AI era only** (2022-11 → 2026-12-11). The rest of the archive only if time allows.
- 2026-12-11 ~14:00 JST — **Phase 2 code:**
  - P1 schema `p1.v1` (`src/hns/schemas/p1.py`): short wire keys, normalized to SPEC names on save. Includes `predictions`, `retrospectives` and `complaints`; no `digest`; no `note` per entity (prose). `bucket_share` is computed in code from the labels and comment roots, not asked of the model.
  - Prompt `p1.v1` (`src/hns/prompts/p1.py`). `WINDOW_SYSTEM` is shared with P3 so the cached prefix matches.
  - Content rules in code (`src/hns/guards.py`, `validate_filter`): entity kinds `person` and `political` exist only so code can drop them; tags and evidence inside C1 threads are dropped; a political/tech-policy term list drops entities, moments and tags; author handles from the window (looked up locally, never sent) are redacted from free text.
  - **Gap fill decision:** missing story labels are filled by a small call holding only those stories' thread starts (~1.5K tokens each), not by a cached re-send of the 500K window. A cached re-send still counts 0.5M against the 5M/min limit.
  - Runner (`src/hns/runner.py`): worker pool gated by calls in flight (9), tokens in flight (4.7M) and input tokens sent in the last 60 s (4.8M). `hns run p1`, `hns status`, `hns cost`. 22 tests pass.

- 2026-12-11 ~14:40 JST — **P1 / AI Ledger pilot: output speed is the bottleneck** (`reports/pilot_p1.md`).
  - Each call generates ~55–180 tokens/s, hidden reasoning included. Reasoning is 60–90% of the output. Nothing reduces it: `low`/`minimal` effort, `reasoning.max_tokens` and `thinking.budget_tokens` were all tried.
  - With 10 calls at once, the account generates ~3.5–5M output tokens/h.
  - The original P1 (~55K output per 500K window) needs ~145M tokens and 30+ h for the AI era. In the combined call, sections come back empty at random (complaints 0 in 7/10 runs).
  - Story labels from title lines cost ~29 output tokens per story.
  - AI Ledger:
    - The full JSON schema covered only 10–23% of candidate comments, at ~850 output tokens per record.
    - **Minimal text lines** covered 88%, at ~77 tokens per record.
  - Proposed to Gio: replace the full-window P1 with targeted passes. Waiting for the decision.
- 2026-12-11 ~14:50 JST — **Gio approved the targeted plan** (replaces the full-window P1; `reports/pilot_p1.md`):
  1. **No full-window P1.**
     - **Entities:** the Judge discovers them from raw story lines and gives each its aliases, case-sensitive aliases and exclude phrases.
     - **Monthly counts:** a deterministic DuckDB keyword pass (`hns items`, `dossier.mentions`) computes them for races and for the L2 tables.
     - **Predictions, retrospectives and complaints:** found by Savant inside each subject's full-history dossier. Dossiers are built by deterministic keyword selection, never by summaries (LONG_CONTEXT §3.4).
  2. **Story labels:** from title lines, for all years. Covers stories with ≥10 comments, plus a deterministic 2% sample of the rest. That's 522K stories in 262 batches (`hns run labels`, 3 calls in flight, ~12 h).
  3. **AI Ledger:** minimal text lines plus the model name (`ai.v2`). It runs on AI-selection packs `ai-sel-*`: AI-titled threads in full, plus AI-mentioning comments with their parent and story title, ~2M tokens a month. Golden 13/13. It started 14:55 on `ai-sel-pilot` (2022-11 → 2023-03) with 6 calls in flight. 2023-04 → 2026-05 is being built as three packs; 2026-06 onward comes after the backfill.
  4. **Judge:** raw input is every story with ≥200 points, with ids (75.6K stories, 2.55M tokens). It runs after the backfill is consolidated, so the list reaches Dec 11.
- 2026-12-11 15:25 JST — **A request is cut off at ~30 min.** The first Judge call (`effort=max`, strict JSON schema, so no streamed reasoning) ended at 1,803 s with no `[DONE]`.
  - Rule: keep every call well under 30 min. *(Correction 16:45: dropping `response_format` doesn't make reasoning stream reliably; it streamed in 33 of 117 calls without a schema, and in 0 of 29 with one.)*
  - The Judge is now two calls on the same cached story list, at effort `high`: (A) eras and entities, (B) races, hypotheses and subjects. Its JSON is validated in code.
- 2026-12-11 16:15 JST — **Backfill done**:
  - HN API, 1.45M items, Aug 22 → Dec 10 23:32 UTC.
  - Roots rebuilt (50.8M items). Threads and items rebuilt for 2026-06 → 12.
  - Judge input rebuilt: 78,350 stories with ≥200 points through Dec 10, 2.65M tokens.
  - New packs: `ai-sel-2026b` (AI selection 2026-06 → 12) and `labels-tail` (12K stories, Aug–Dec). Both are queued (`scripts/ai_chain.sh`, `scripts/after_pid.sh`).
  - **Items for all of HN** (`hns items`, one row per story or comment, 6.6 GB) and the **keyword mention pass** (`hns lc mentions`, 236 Judge entities over all of HN in ~3 min) are built.
  - Aliases go through a documented sanitizer (`dossier.sanitize_aliases`):
    - drop 1–2 character aliases and URL tokens
    - drop dictionary-word aliases, unless they are the entity's name: those become case-sensitive, except a curated list that is safe in lowercase (python, rust, git, …)
  - The Judge's first stage-B call returned nothing, by choice: it declined to invent counts. Stage B now gets a deterministic yearly count table, which SPEC §5.3 input #2 called for anyway.

- 2026-12-11 16:40 JST — **Development Judge and L1–L3 pilot done** (`reports/pilot_longctx.md`).
  - **Judge** (two stages, effort `high`): 10 eras, 236 entities, 32 races, 21 hypotheses, 52 subjects. Stage B reused 2.58M cached tokens.
  - **Pilot** (5–8 min per call, 4–35K output each, 0 bad ids):
    - L1, quantum computing: 80 predictions judged; HN's consensus was "most wrong in the 2010s, overtrusting D-Wave".
    - L2, IPv6: 30 canonical issues, e.g. "fixed: HN itself got IPv6 in Jan 2024", verified against the cited comments.
    - L3, editor wars: 5 phases and 4 flips.
  - **Integrity rule added:** L1 outcome evidence must have a larger HN id than the prediction (ids grow with time). Otherwise the verdict becomes `model_knowledge`.
  - **Final Judge (`v1`)** started 16:37 on the full list through Dec 10. Stage A is followed by an automatic keyword pass for its own entities, then stage B gets the count table.
  - Throughput: ~43K output tokens/min across all calls.
  - Three AI Ledger windows failed at 15:48:00 with empty streams; a SubQ server event cut several open streams at once (not all of them; corrected 00:10 Dec 12). The client now retries those, and the failed windows get re-run at the end of the chain.
- 2026-12-11 16:50 JST — **Docs for the judges** (Gio's request): `README.md` (what it is, how Savant is used, the pieces), `JOURNAL.md` (the build as it happened, corrections included) and `JUDGES.md` (one section per contest criterion: long context, execution, usefulness, originality, with ids to check and notes for the Savant team). Contest page read: judged on those 4 criteria. The README must say how Savant was used, and entry needs an X post with a demo plus the entry form, by Dec 15 11:59pm PT.
- 2026-12-11 16:50 JST — Added `SAVANT_FIELD_NOTES.md`: limits, errors, server faults, speed, caching and model behavior, all from `runs/ledger.jsonl`, plus problems outside SubQ and our own mistakes. **Correction found while recounting:** reasoning streams in 0/29 schema calls and only 33/117 calls without a schema. Dropping `response_format` is not a reliable keep-alive; short calls are the fix.
- 2026-12-11 16:57 JST — **Final Judge `v1_ge200_run1`**: input is 78,350 stories with ≥200 points through Dec 10. Stage A 508 s → 11 eras, 176 entities; then a keyword pass (80 s); stage B 682 s with 2.68M cached → 34 races, 28 hypotheses, 67 subjects; 0 schema errors. All L1–L3 dossiers are being built for the estimate. **The L1–L3 full run is a full pass and waits for Gio's go-ahead.**
- 2026-12-11 20:46 JST — **Gio approved the L1–L3 full run with curated subjects, and rebalanced the slots** (L1–L3 3, AI Ledger 6, labels 1).
  - Curation (`reports/subjects_v1.md`, `runs/judge/v1_curated.json`): 67 → 58 subjects. 9 duplicates or mismatches dropped; 15 single-focus subjects narrowed to their main entity; comparisons kept.
  - That's 27 L1 + 47 L2 + 39 L3 = 113 calls, ≈138M input tokens, ≈3M output, ~5 h on 3 slots (`scripts/lc_chain.sh` → `runs/lc_v1.log`).
  - `hns lc run` now uses the shared Limiter (≤3.6M dossier tokens in flight), runs the biggest first, resumes, and writes `failed.jsonl`.
  - Labels were restarted at 1 slot (resumable); the label tail is queued behind them.
- 2026-12-12 00:15 JST — **L1 done** (27 subjects, 126 min). New `hns lc report` (`src/hns/l1_report.py`, no model call) applies the timestamp rules:
  - evidence ≥90 days after the prediction: 141 ids removed, 83 verdicts → `too_soon`;
  - politics filter: 2 dropped;
  - username check against the cited comments' handles: 1 dropped.

  That leaves 993 judged and a hit rate of 55% (52% with partly as half) → `reports/l1_did_hn_call_it.md`. Measured prediction → evidence distance inside the context: median 308K tokens, 76% ≥100K, 15% ≥1M; median 4.1 years.
  - Client fix: `[DONE]` with no usage and no `finish_reason` is now a retryable failure. It was seen at 23:52 with one line of content. L2 gpu-shortage was set aside to `L2/_truncated/` and re-queued after L3 (`after_pid.sh 64201`).
  - Field notes corrected: server events cut 2–5 of the open streams, not all of them.
- 2026-12-12 00:35 JST — **Judging-criteria push** (Gio: "let's do that while it is running"):
  - **Ablation** `hns ablation run` (`src/hns/ablation.py`): arm A, chunked (~100K slices + merge); arm B, RAG (bge-small via fastembed with onnxruntime 1.19.2, the last with Intel Mac wheels; 16K tokens retrieved per prediction, batched into ~95K calls). Subjects: vcs-migrations, cloud-hosting-costs, sqlite-everywhere, open-weight-models. ≈70 calls, ≈6M input, ≈$1. Running at 1 slot; labels paused at 128/262 to free it.
  - **Audit** of 40 L1 verdicts → `reports/l1_audit.md` and `runs/longctx/<run>/L1_audit.json`. The L1 report now flags title-only evidence.
  - **Quality guard** `longctx.suspect()`: >10% invalid ids or <1K reasoning on >200K input → output set aside in `_suspect/` and the subject fails. 4 existing outputs moved; `scripts/lc_reruns.sh` re-runs L2, L1 and L3 after the chain.
  - The username check exempts catalog entity words (a false positive on "SQLite").
  - `hns site` → `site/` (page.html + data/*.json + index.html for GitHub Pages). Private artifact preview: https://claude.ai/artifact/49KViRMdDA6yN7idymadX2.
  - `.gitignore` fixed (`!.env.example`; anchored `/data/`, `/runs/`). No commit yet.
  - First commit `21349d4` (68 files) pushed to a **private** repo, github.com/rage-engage/hackernews-sweep (Gio: private now, public before the deadline).
- 2026-12-12 07:40 JST — **L1–L3 complete.** 113 calls over 150M input tokens; the guard re-ran 5 (4 fixed; L2 bsd-vs-linux kept as low-confidence). L1: 991 judged, 55% (52%), distance median 282K tokens (77% ≥100K, 13% ≥1M). L2: 1,147 issues, 17 fixed. L3: 251 phases, 180 flips; added to `site/` as "Changed its mind".
  - **Ablation bug (ours):** every arm crashed at 00:42 on `enc(text)` before any API call, unnoticed while waiting on Gio. Fixed (`enc().encode_ordinary`) and relaunched at 07:31 at concurrency 4. Labels stay paused until it finishes.
- 2026-12-12 18:30 JST — **Ablation A/B done (08:10); arm D running.** 4 subjects. Full context C: 151 judged, 68 settled ≥5 y. Chunked A: 280 judged, 7 ≥5 y, 29/68 of C's long calls, 2/12 gold. RAG B (handed C's predictions): 149 judged, 68 ≥5 y, 65/68, 6/12 gold, 78% same direction. Conclusion so far: long context beats chunking; it doesn't beat retrieval at *judging*, and its L1 edge is in *finding*. Added **arm D** (A's predictions → B's retrieval and prompt; `hns ablation run --arms D`, ≈130 calls, ≈$2–3 list, 4 slots, launched 18:22). JUDGES §1 rewritten with the table, and the Git example's "no retriever could fetch it" claim removed (B and A both got it).
  - Story labels done: labels-all 262/262 (resumed 11:02 at 4 slots, 134 batches, 363 min, 0 failed) and labels-tail 6/6 (17:29). Next: topicmix.
  - Platform: 08:37–08:42 silent stall on all 6 open AI calls (30-min read timeout, then retried OK); 5 no-usage `[DONE]`s 07:06–07:28; 2 short drops. Field notes §2 updated, plus ask #6 (heartbeat).
  - Our slips: no follow-on job queued, so 4 slots idle 08:10–11:02 and 17:29–18:22. Scorer glob `b*.json` matched `batches.json` (fixed to `b[0-9]*.json`).
  - AI Ledger 2025a at 277/325, then `ai_chain.sh` starts ai-sel-2026b automatically (200 windows, ≈27M est tokens, ≈10 h at 6 slots, ≈$13 list).
  - Next: L2 ablation design (proposed; issue-level matching needed for scoring).
- 2026-12-12 18:50 JST — **Arm D done (18:47, 129 calls, 11.6M in / 0.43M out, $1.37).** D (A's predictions → RAG): 501 judged, **143 settled ≥5 y** (C: 68), 39/68 of C's long calls (A never surfaced the rest), 6/12 gold, 69% same direction on 85 shared. **Decision: we no longer claim L1 needs long context.** JUDGES §1 table row and text rewritten; README status updated. Open: hand-audit a sample of D's verdicts; L2 ablation.
- 2026-12-12 19:10 JST — **Hand check of arm D** (`reports/ablation_audit_D.md`, `runs/ablation/v1_ge200_run1/D_audit.json`): 15 of the 108 D-only verdicts settled ≥5 y, seed 20261212. 4 supported, 1 strength off, 8 not a forecast, 2 wrong (full-context audit: 26/4/5/5 of 40). Confound: the D judge prompt (reused from B) had no reject verdict. **Arm E** = D + `not_prediction` (`RAG_STRICT_INSTRUCTIONS`), launched 18:52 at 4 slots, ≈$1.4. JUDGES/README softened from "L1 doesn't need long context" to "not claimed until E is in". JOURNAL 19:30 entry corrects the 19:00 one.
- 2026-12-12 19:20 JST — **Arm E done (18:52 → 19:16, 129 calls).** 413 judged, 119 ≥5 y, 33/68 of C's long calls, 4/12 gold; 91 rejected as `not_prediction` after the 90-day rules (92 raw), but only 3 of the 8 hand-flagged non-forecasts. New "Verdict mix" table in `reports/ablation.md`: came_false 16% (C) vs 9% (B), 5% (D), 6% (E); on shared predictions B agrees with C's came_false 9/21 and came_true 24/32. **L1 claim settled:** retrieval reaches old outcomes; full context wins on selection and on finding failures. JUDGES §1, README, JOURNAL and the audit report updated. Next: L2 ablation design.
- 2026-12-12 19:25 JST — **L2 ablation built** (`src/hns/ablation_l2.py`; `hns ablation l2-run` / `l2-report`). Subjects: cloud-hosting-costs, vcs-migrations, web-servers, single-board-computers. A2 = ~100K slices + merge; B2 = RAG handed C's issues (~16K tokens of most similar comments from any year each). ≈63 calls, ≈5.6M input, ≈$1 list. Smoke-tested offline first (loader round-trip, slices, parse of C's raw output with 0 bad ids, scorer on C alone). Queued behind the AI pilot re-run (`after_pid.sh`), 4 slots; auto-scored to `reports/ablation_l2.md` with status disagreements in `runs/ablation/<run>/L2/disagreements.json` for a hand check.
  - AI pilot re-run of its 8 failed windows started on the free slots (pid 46064).
- 2026-12-12 20:30 JST — **VPN relay switch (20:14–20:19) orphaned 7 in-flight calls** (byte counters flat 7+ min; Mullvad daemon log). Killed the 2025a and pilot Python processes; queues advanced: `ai-sel-2026b` (6 slots) and the L2 ablation (4) started 20:28; 2025a leftovers (22 windows) then pilot (1) queued behind the ablation (waiter pid 56237). Mullvad log shows no tunnel change Dec 11 07:30 → Dec 12 20:14, so the §2 server events stand.
- 2026-12-12 21:42 JST — **L2 ablation done** (A2 slices 20:28→21:41, B2 21:07→21:37). C 107 issues. A2 chunked: 139 issues, matched 64/107 at cos≥0.80 (82 at ≥0.75), status same 39/64, C's ≥10y open kept open 19–25/33. B2 RAG handed C's issues: 106/107, status same 71/106, 32/33 kept open. **Hand check of the 19 C=faded vs B2=open/recurring/fixed disputes** (`reports/ablation_l2_audit.md`, `runs/ablation/<run>/L2/audit_faded.json`): B2 right 8, C right 6, unclear/neither 5. **Decision pending (Gio): pitch.** JUDGES §1 now drops "a short-context model can't do this" for L1/L2 and states the narrower supported claims; README "Proving it needs long context" → "Testing whether…". Judge and L3 not ablated.
- 2026-12-12 23:50 JST — **AI Ledger 2025a complete** (325/325; the 22 leftovers 21:42→23:50, 0 failed). Pilot pack's last window running. 2026b at ~57/200 on 6 slots, ETA ≈08:00 Dec 13. After the pilot window, 4 slots are free with no approved work queued (L4 journeys / further ablations need Gio's go-ahead).
- 2026-12-13 08:15 JST — **All Savant passes done.** AI Ledger complete: ai-sel-2023b 114, 2024 112, 2025a 325, 2026b 200 (20:28→08:11, 0 failed), pilot 74. No Savant jobs running. Ledger totals: 2,587 attempts (66 failed and retried), 398M input (25M cached), 90M output (77M reasoning), **$82.32 list** ($3,288 Opus-equivalent), all inside the free period. Next (no model calls): AI Pulse aggregation (k ≥ 20) and charts; site rebuild; pitch decision (Gio); commit/push (Gio); videos and X post.
- 2026-12-13 — **Renamed to `hn-hindsight`** (Gio's pick). GitHub repo renamed (old URL redirects), remote updated, description and topics set; README/site title "HN Hindsight"; Python distribution renamed in pyproject/uv.lock (CLI stays `hns`); local folder unchanged. Pre-commit checks: `.env`, `data/`, `runs/`, `/videos/` ignored; no `.env` values or key patterns in the 28 files committed.
- 2026-12-13 08:20 JST — **AI Pulse aggregates built** (`hns aipulse`, `src/hns/aipulse.py` rewritten for ai.v2 records). 1,340,054 provider mentions in 611,445 comments by 79,876 hashed authors, 2022-11 → 2026-12. Weekly/monthly/quarterly per provider: current users, unhappy, stuck, Bayesian-smoothed net sentiment with 90% band, praise; usage share; multi-homing; switch flows; churn intent; lock reasons; aspect reasons; intent→action (deterministic baseline, 180 days: 655 of 1,094 re-seen considerers acted). Published file `site/data/aipulse.json`: checked 0 author hashes, 0 people-count cells under k=20. Hashed per-mention tables stay in `data/aipulse/`.
- 2026-12-13 — **AI Pulse report + hand check.** `reports/ai_pulse.md` (share of tagged current users, net sentiment, completed switches by year, churn intent, lock-in, multi-homing, intent→action) and `reports/ai_pulse_audit.md` (46 tags, seed 20261213: current 20/30 ok + 3 borderline; completed switches 11/12; considering 2/4). Audit JSON in `data/aipulse/audit.json`. Next: site rebuild with an AI Pulse tab and the ablation results.
- 2026-12-13 09:45 JST — **Free-day Savant runs (Gio: "run all that we can").**
  - **L3 ablation** (`src/hns/ablation_l3.py`, `hns ablation l3-run/l3-report`; 6 subjects, 73 calls, ~$1): A3 175 flips vs C 32; within ±3 mo 26/32 matched (chance 12); hold median 0.33 y vs 2.62 y; 59% vs 0% reversed within 6 mo; lasting-filter leaves 29, only 5 match. JUDGES §1 updated (L3 = the long-context claim).
  - **Launch markers** (`hns aipulse-launches`): 60 events → `site/data/launches.json`.
  - **L4** (`src/hns/l4.py`, `hns l4 build/run/report`): cohort 2,289 people, 146,519 comments, 19 shards ≈17.4M tokens. First launch hit `429 Concurrent input tokens` (our 16M in-flight cap; documented limit 5M). Prompt v1 under-covered (19–47% of people) → v2 requires one SUMMARY per person; rerun at `--inflight 4.5e6`, concurrency 9. v1 outputs in `data/l4/out_v1_partial/` (unused).
  - One L3 merge call stalled silently (no VPN change); killed and reran the merge only.
  - Site: AI Pulse tab (share/people chart with launch dots + table, flows by year, talk vs walk, sentiment small multiples, multi-homing, lock-in), ablation section in How it works; artifact republished (v4).
- 2026-12-13 11:20 JST — **L4 done.** v3 batches ≤40 people (~300K tokens), 60 shards, mean coverage 93% (min 70%), 0 retries needed. 2,073 people with journeys, 10,110 state lines (159 out-of-vocabulary dropped, 4 bad ids). Talk vs walk: 1,051 considered → 164 left (16%), median 60 days, 24 returned. `reports/l4_journeys.md`, `site/data/l4.json` (k ≥ 20). v1/v2 partial outputs kept in `data/l4/out_v1_partial`, `out_v2_partial` (unused). Site rebuilt (L3 extras + L4) and artifact republished (v5).
- 2026-12-13 12:30 JST — **Jev / "New to the model"** (`src/hns/newtech.py`, `hns newtech build/run`): dossier of all HN items on Jev since 2026-06 (975 threads, 5,857 items, ~421K tokens), one Savant call (149 s, $0.05), 40 lines, 2 bad ids; spot-checked 12, corrected 1 (person's name + unrelated citation), 1 inference. Site tab added; `reports/jev.md`; JUDGES/README/JOURNAL updated. Found: AI Pulse's fixed alias list missed Jev entirely.
  - Judge ablation skipped: the Judge's eras are calendar blocks (2006–09, 2010–11, … then yearly), so a chunked comparison would be uninformative.
  - `hns aipulse-verify`: Savant re-judged 600 "current" tags (100/provider); agreement with the 26 hand labels only 15/26 → not published.
- 2026-12-13 — **Discovery without a name list** (`hns newtech discover`): 4,893 stories ≥100 pts Jun–Dec 2026 (~152K tokens), one call (491 s): 200 new AI items, 21 groups, 1 bad id; 130 not matched by our `mentions_ai` keyword list (name or cited titles). Parser field-index bug fixed and re-parsed from the saved raw. Site: "Everything else it found that's new" section.
- 2026-12-13 15:58 JST — **Pre-public sweep + closed-book control.** Full-history blob scan: no key/salt, no forbidden paths, no pseudonyms in published data; username scan of tracked files (14,626 distinctive handles) found one real handle in a synthetic eval fixture → replaced. `hns newtech closedbook` (5 calls, $0.005): Jev closed book = wrong (tax/accounting agent); 199/200 discovered names UNKNOWN. Site control section; `site/og.png` + link-preview tags; `scripts/cards.py`; Pages workflow (skips while private).
- 2026-12-13 17:10 JST — **New to the model → ten subjects** (`hns newtech subjects`; SUBJECTS registry in newtech.py; rule: top item per top-10 family). 9 calls, 2.8M tokens, $0.31; closed book UNKNOWN 9/9 (Jev the only fabrication). Line-level SPOT_LINES; corrections for cowork/gemini4 WHO; 2 claude5 lines dropped by the politics guard. `reports/new_to_the_model.md`; site tab rebuilt (overview table + per-subject detail, phone layout); `scripts/walkthrough.py`; card_newtech.png; artifact v9.
- 2026-12-13 22:10 JST — **L3 stress test** (`hns ablation l3-stress-run` / `l3-stress-report`; arms C2 rerun, S/S2 random ~100K, R search-picked ~100K, plus A3 on 6 big subjects): 205 attempts, 38M in, $4.46. Rerun agrees with C 23% ±3 mo / 43% ±1 y; S 23%, S2 26%, R 23%; A3 18% with 58% undone in 6 mo. **Decision: we no longer claim L3 needs long context** (it needs the whole timeline in one view). JUDGES §1, README, site (How it works table, Changed-its-mind caveat), social drafts, field notes updated; hand check of 12 chunked flips (9 thread tone); cost.md regenerated (2,955 calls, $91.61). 13 × 429 from my overlapping processes, retried.
- 2026-12-14 21:30 JST — **dataset/ + license.** `scripts/export_dataset.py` (no model call) writes 42 files, 14 MB: L1–L3 rows, AI Pulse aggregates (k ≥ 20), topic mix + 534,164 per-story labels, runnable `catalog/catalog.json`, ablation arms, calls and cost. Filters as on the site, then a full-dataset final scan (politics, handles of all 14,695 cited authors); dropped 30 rows. catalog.json check: mentions for 2 months and 2 of 3 dossiers byte-identical; editor-wars L3 differed by one tied thread → `top_threads` tie-break by root id (deterministic now). README: Run it on your own subject. LICENSE MIT (code), dataset/LICENSE CC BY 4.0. Repo still private.
- 2026-12-15 00:40 JST — **History rewrite, fresh repo.** JOURNAL.md (personal build notes) is now local-only and git-ignored; JUDGES.md points to this progress log instead. It was removed from every earlier commit (`git filter-branch --index-filter`); dates, authors and messages unchanged, and every other file byte-identical commit by commit (so commit IDs changed). The old GitHub repo was renamed `hn-hindsight-old` (private backup) and the cleaned history pushed to a new private `rage-engage/hn-hindsight`.
- 2026-12-15 — **Public.** Final history sweep clean (no key/salt, no data/runs/videos/.env/JOURNAL.md ever committed, no pseudonyms). Repo made public; Pages source set to GitHub Actions (the workflow wasn't registered after the fresh push, so a commit to pages.yml registered and ran it). https://rage-engage.github.io/hn-hindsight/ serves the page, og.png and every data file (200).
- 2026-12-15 08:40 JST — **Easter egg: the pelican test** (`src/hns/pelican.py`, `hns pelican build/run/publish`). Dossier: every HN story/comment since 2024-10 mentioning a pelican with a bicycle/bike (1,040 comments + 39 stories, 156K tokens) plus deterministic tables (items per quarter; model-launch threads with pelican comments: 2024 0/10, 2025 8/13, 2026 13/19). 3 calls, $0.035 (first after the free period): history (38 lines kept, 0 bad ids), Savant's own SVG cold, and after reading (window cached: 159,232 of 159,378 tokens). Filters: politics, cited-author handles, verbatim ≤20-word quotes; 1 quote excluded by hand (battlefield joke). Spot-checked 4 lines, all held. SVGs stripped of scripts/handlers/outside links and shown as <img>. Hidden view `#pelican`, reached from a small pelican in the footer. Totals now 2,958 calls, $91.64 (cost.md, README, dataset, og.png, drafts updated).

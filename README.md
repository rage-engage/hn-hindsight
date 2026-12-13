# HN Hindsight

*Repo `hn-hindsight` (it started as `hackernews-sweep`; the command-line tool is still `hns`).*

**What has Hacker News believed, predicted, complained about and changed its mind about over 20 years? We read the history in full contexts to find out.**

This repo reads Hacker News from its first story (Oct 2006) to Dec 10, 2026. That's about **50.8 million stories and comments**, read with **SubQ Savant** (`subq-savant-1.4`, 4M-token context). Every reasoning step gets **one whole subject's full 20-year history in one context**: a technology, a company, an idea, or HN as a whole. It's raw text in time order. There are no summaries and no retrieval.

It's our entry for Subquadratic's [Contextmaxxing Competition](https://subq.ai/contextmax). #BuiltWithSavant

> **Status (Sun Dec 13):** all Savant passes are done.
> - **991** judged predictions ([report](reports/l1_did_hn_call_it.md), [hand audit](reports/l1_audit.md));
> - **1,147** long-running issues, of which **17** are marked fixed;
> - **180** opinion flips across 39 subjects;
> - **AI Pulse:** 611K AI comments by ~80K people, Nov 2022 → Dec 2026 ([report](reports/ai_pulse.md), [hand check](reports/ai_pulse_audit.md)). Per-person journeys for 2,073 people ([L4](reports/l4_journeys.md)): only 16% of people who said they were considering leaving a provider later said they left.
>
> - **New to the model:** from ~421K tokens of HN alone, Savant worked out what **Jev**, a model family launched after its training data ends, is, how it works, and the clones and competitors that grew around it ([report](reports/jev.md)). From Jun–Dec 2026 headlines alone, with no name list, it found 200 new AI things in 21 families. 130 of them our own keyword list would have missed.
>
> To browse it all, build `site/` with `uv run hns site` and serve the folder.
>
> **Ablations** ([L1](reports/ablation.md), [L2](reports/ablation_l2.md), [L3](reports/ablation_l3.md)):
> - Full context beats time-chunking on everything we measured.
> - Retrieval matches it at reaching old outcomes (L1) and checking issue status (L2).
> - **Only full context recovers which changes of mind lasted (L3).** Chunking finds the moments, but 59% of its "flips" reverse within six months; full context's hold a median of 2.6 years.
>
> So we claim that, and not "a short-context model can't do this". [JUDGES.md](JUDGES.md) §1 has the numbers, and what we got wrong.

---

## What it finds

| Question | How Savant answers it | Output |
|---|---|---|
| **Did HN call it?** (L1) | It reads every comment about a subject that looks like a prediction, from 2007 on, plus what HN said in later years. Then it judges each prediction against HN's own later comments, citing them. | Predictions with verdicts and the later comments that settle them; HN's hit rate by era |
| **What never got fixed?** (L2) | It reads every complaint and feature request about a subject across all years. It merges them into canonical issues and dates each one. | First seen, last seen, and status: still open, fixed (with the comment that says so), faded or recurring |
| **When did HN change its mind?** (L3) | It reads a subject's top threads from every quarter of its history. | Consensus phases, the flips between them, and the thread that triggered each flip |
| **What is HN about?** | It labels 534K stories into 25 topic buckets. | The hacking / curiosity / off-topic mix, year by year since 2007 |
| **AI Pulse** | Per comment: which AI provider and model the writer uses, is trying or left, their sentiment, lock-in and switches. | Weekly "Steam charts" for AI assistants, built from what HN says. Authors are hashed and counts are published only for groups of 20 or more. |
| **The Judge** | It reads **every story with ≥200 points from 2006 to today** in one context (78K stories, 2.65M tokens), with deterministic mention counts. | HN's eras, a canonical entity catalog with aliases, bar-chart races, hypotheses to check, and the subjects for L1–L3 |

Early examples from the pilot ([reports/pilot_longctx.md](reports/pilot_longctx.md)):

- **Quantum computing (L1):** "HN got the broad limits right: no practical QC, no crypto break… It was most wrong in the 2010s, overtrusting D-Wave qubit counts and 'a few years' timelines." That's 80 predictions judged, 2009 → 2026.
- **IPv6 (L2):** 30 long-running issues. The longest-open is "slow global adoption", from 2008-03 to today. One is fixed: "Hacker News lacked IPv6 until it was enabled in January 2024." Checked against the cited comments.
- **Editor wars (L3):** 5 phases and 4 flips. One flip is in 2015-04: "VS Code's launch and the Neovim fork gave alternatives that were free, fast and actively developed."

---

## How Savant is used

Savant does all the reading and reasoning. Claude Code (Opus 5.5) wrote and ran the harness. The rule we followed is **tag locally if you must, but reason over whole subjects** ([docs/LONG_CONTEXT.md](docs/LONG_CONTEXT.md)).

| Step | Input per call | What's long-context about it |
|---|---|---|
| **Judge** | 2.65M tokens: every 200+ point story, 2006 → 2026, raw, plus a deterministic count table | The whole history of HN in one context. Eras and races come from seeing all 20 years at once. |
| **L1 / L2 / L3** | 0.5–3.3M tokens per subject: all of its candidate comments from all years, raw, time-ordered, each with its thread title and parent | A 2009 prediction and the 2024 comment that settles it are years apart and share no words. Only a context that holds both can link them. |
| **L4 (AI journeys)** | ~3.4M tokens per shard: the full 2022 → 2026 AI history of a batch of pseudonymous authors | It tracks a person's "thinking of leaving" (2023) through "came back" (2025), including implied references. |
| **AI Ledger** | ~150K tokens of AI-related threads | Local tagging. Threads are kept whole so that sarcasm and "it" resolve. |
| **Story labels** | 2,000 title lines per call | Local tagging, for the topic mix. |

**Selection, never summaries.** When a subject's history is larger than 3.3M tokens, it's cut down deterministically: keyword and cue matching, then even thinning over time. No model-written summary ever feeds a reasoning step.

**Testing whether it needs long context.** An ablation harness runs the same instructions several ways: on time-chunked input (map-reduce), on vector-RAG retrieval (local `bge-small` embeddings), and on full context. Then it reports what each arm missed. L1 has run five ways (chunked; RAG; chunked-then-RAG, with and without a reject option); L2 three ways (chunked; RAG; full). See [reports/ablation.md](reports/ablation.md), [reports/ablation_l2.md](reports/ablation_l2.md) and [JUDGES.md](JUDGES.md).

---

## Pipeline

```
HF dataset (2006 → 2026-08-21) + official HN API backfill (→ 2026-12-10)
        │
        ├─ hns pack roots / threads         thread trees, cleaned HTML, tree order        (DuckDB, no LLM)
        ├─ hns items                        one row per story/comment, clean text, 6.6 GB  (no LLM)
        │
        ├─ hns judge build / run            Savant: eras, entities + aliases, races, hypotheses, subjects
        ├─ hns lc mentions                  keyword pass with the Judge's aliases over all of HN (~4 min)
        ├─ hns lc build / run --task L1|L2|L3   subject dossiers → Savant, one context per subject
        │
        ├─ hns ai-select → hns run ai       AI Ledger: minimal per-comment lines → hns ai-pulse (hashed, k ≥ 20)
        ├─ hns labels-build → hns run labels → hns topicmix
        │
        ├─ hns lc report                    L1 aggregation: 90-day evidence rule, politics and username checks → reports/
        ├─ hns ablation run                 the same L1 task chunked (map-reduce) and with vector RAG, for comparison
        ├─ hns site                         site/: browsable results (data JSON + page), also served as the demo
        └─ hns status / hns cost            progress, throughput, list price and Opus-equivalent from runs/ledger.jsonl
```

Every Savant call is streamed, retried with backoff and logged to `runs/ledger.jsonl` (tokens, cached, reasoning, latency, cost). Runs are resumable and idempotent: outputs are written atomically and skipped when they're already valid.

### Content rules, enforced in code

- **Politics, including tech policy, is count-only.** It's labeled C1 and counted in the topic mix, and nothing more: no entities, sentiment, races, quotes or findings. Code drops `person` and `political` entities and any tag inside a C1 thread, and applies a political-term filter (`src/hns/guards.py`).
- **No usernames.** Prompts never contain author names. Outputs are checked against the window's author handles, which are looked up locally and never sent.
- **AI Pulse** counts people only through `HMAC-SHA256(salt, author)`, joined in DuckDB after extraction. Only aggregates with **k ≥ 20** are published.

---

## Run it

```sh
uv sync
cp .env.example .env          # SUBQ_API_KEY, HNS_SALT
uv run hns download           # HF parquet → data/raw (≈12 GB)
uv run hns hnapi              # backfill after the HF cutoff from the official HN API
uv run hns pack roots && uv run hns pack threads --from 2006-10 --to 2026-12
uv run hns items --from 2006-10 --to 2026-12

uv run hns judge build && uv run hns judge run --tag v1
uv run hns lc mentions runs/judge/v1_ge200_run1.json
uv run hns lc build runs/judge/v1_ge200_run1.json --task L1
uv run hns lc run   runs/judge/v1_ge200_run1.json --task L1

uv run hns run labels --dry-run      # every pass prints a token/time/cost estimate first
uv run hns status && uv run hns cost
uv run pytest
```

## Repo map

| Path | What |
|---|---|
| `src/hns/client.py` | Savant client: raw SSE streaming, retries, ledger |
| `src/hns/runner.py` | Pipelined runner: a limiter on calls in flight, tokens in flight and input tokens per minute |
| `src/hns/pack.py`, `clean.py`, `dossier.py` | Threads, items, keyword mentions, alias sanitizer |
| `src/hns/passes/` | `judge`, `longctx` (L1–L3), `ai_ledger`, `labels`, `p1_discover` (piloted, then dropped) |
| `src/hns/prompts/`, `schemas/` | Versioned prompts and output formats |
| `src/hns/guards.py` | Politics and username rules |
| `src/hns/aipulse.py`, `topicmix.py` | Deterministic aggregates |
| `docs/` | SPEC, PLAN (with the engineering log), LONG_CONTEXT, AI_PULSE |
| `reports/` | Measured findings: API probe, pilots, estimates, topic mix |
| `JOURNAL.md` | The story of the build, with every correction |
| `JUDGES.md` | For the contest judges |
| `SAVANT_FIELD_NOTES.md` | Measured limits, errors, server faults, speed and caching, plus our own mistakes |

## Data and attribution

- Data: [open-index/hacker-news](https://huggingface.co/datasets/open-index/hacker-news) (ODC-By), plus the official [Hacker News API](https://github.com/HackerNews/API) for Aug 22 → Dec 10, 2026.
- Content © its authors on Hacker News / Y Combinator. Quotes in videos are ≤20 words, linked to the item, and credited "HN comment, <month year>".
- Raw data, windows, run outputs and the author-hash table are never committed (`data/`, `runs/` are git-ignored).

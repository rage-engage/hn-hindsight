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
> - **New to the model:** ten 2026 AI launches Savant didn't know: GPT-6, Gemini 4, Claude Fable 5, Kimi K3, Meta Muse, Jev and more. Asked with no documents, it said UNKNOWN to 9 and made up an answer for the tenth. Given everything HN said about each, one call apiece, it worked out what each is, how it works and what it competes with, citing the comments ([report](reports/new_to_the_model.md)). From Jun–Dec 2026 headlines alone, with no name list, it found 200 new AI things in 21 families. 130 of them our own keyword list would have missed.
> - **Misc: HN goes through waves. Was any of them like AI?** Savant read the title of every popular story (100+ points, 2007 → Dec 23 2026, about 2.2M tokens) in one context and named 44 waves on its own, from Ruby on Rails, NoSQL and the iPhone App Store to crypto, COVID and coding agents, then tagged all 187,587 titles since 2009. At its peak in Dec 2026, AI was 22% of popular stories: 1.9× the biggest earlier wave (startup and YC culture, 12% in Aug 2010), 2.6× COVID (8.4%, Mar 2020) and more than 4× crypto (5.3%). AI has stayed above 5% for 49 months straight; no other wave managed more than 28. 19 of the 31 "too much X" posts are about AI. Politics is counted, never reported.
> - **Misc: is HN turning into a complaints desk?** 4,418 of 191,333 popular stories (100+ points, 2009 → Dec 20 2026) have a "1-star review" headline: a grievance against a company or product ("X banned my account", "X is a scam", "Don't use X"). The share peaked early (3.6% in 2009 and 2011), bottomed out in 2014–2017 (~1.7%), and is back to 2.7% in 2026, the highest year since 2012. December 2026 is running at 3.5%, and 13 of its 28 are about Anthropic or Claude. Local tagging (two passes over shuffled title batches, 82 of 100 clear in a hand check), not a long-context claim; politics is counted, never reported.
> - **Misc: who got hired through HN?** 765 comments say HN got them a job (403 via a "Who is hiring?" post, 108 after posting in "Who wants to be hired?"), and since 2023 HN's monthly threads have had more people looking than job posts. A side question on the site's Misc tab: Savant tagged 5,391 candidate comments one at a time, so it's local tagging, not a long-context claim.
>
> **The results as CSV and JSON are in [`dataset/`](dataset/)** (CC BY 4.0). That covers every judged prediction, issue and flip with the HN ids behind it, the AI Pulse aggregates, the topic label of 534K stories and the subject list the code reruns. To ask about your own subject, see [Run it on your own subject](#run-it-on-your-own-subject).
>
> **Browse it all at https://rage-engage.github.io/hn-hindsight/.** To build the site yourself, run `uv run hns site` and serve `site/`.
>
> **Ablations** ([L1](reports/ablation.md), [L2](reports/ablation_l2.md), [L3](reports/ablation_l3.md), [L3 stress test](reports/ablation_l3_stress.md)):
> - Full context beats time-chunking on everything we measured.
> - Retrieval matches it at reaching old outcomes (L1) and checking issue status (L2).
> - **Which changes of mind lasted (L3) needs the whole history in one view, not long context.** Chunked reading reports about 6× as many flips (359 against 57) and 58% reverse within six months. A 100K sample of all 20 years keeps the long shape and agrees with full context about as well as full context agrees with its own rerun.
>
> So we claim less than we set out to: read whole histories, never time slices; one long call judges predictions best. Not "a short-context model can't do this". [JUDGES.md](JUDGES.md) §1 has the numbers, and what we got wrong.

---

## What it finds

Browse everything in `site/` (`uv run hns site`, then serve the folder). Every claim links to the HN comments behind it.

| Question | How Savant answers it | Output |
|---|---|---|
| **Did HN call it?** (L1) | It reads every comment about a subject that looks like a prediction, from 2007 on, plus what HN said in later years. Then it judges each prediction against HN's own later comments, citing them. | 991 judged predictions; HN's hit rate is 55%, shown by era ([report](reports/l1_did_hn_call_it.md), [hand audit](reports/l1_audit.md)) |
| **What never got fixed?** (L2) | It reads every complaint and feature request about a subject across all years, merges them into canonical issues and dates each one. | 1,147 issues: still open, recurring, faded, or fixed (with the comment that says so) |
| **When did HN change its mind?** (L3) | It reads a subject's top threads from every quarter of its history in one context. | 180 flips across 39 subjects: consensus phases, the flips between them, and the thread that triggered each flip |
| **AI Pulse** | Per comment: which AI provider the writer uses, how they feel, and any switch. Then per person (L4): their whole 2022–2026 AI history, under a pseudonym. | Who HN commenters say they use, month by month; who left whom; and talk vs. walk: only 16% of "thinking of leaving" turned into "left" ([report](reports/ai_pulse.md), [L4](reports/l4_journeys.md), [hand check](reports/ai_pulse_audit.md)) |
| **New to the model** | Every Jun–Dec 2026 headline with no list of names, to find what's new. Then, for ten of those launches, everything HN said about each, one call apiece. Plus the same questions with no documents, as a control. | 200 new AI things in 21 families (130 our own keyword list would have missed). For ten of them (GPT-6, Gemini 4, Claude Fable 5, Kimi K3, Jev…): what it is, how it works, its family, all cited. Closed book it said UNKNOWN to 9 of 10 ([report](reports/new_to_the_model.md)) |
| **What is HN about?** | It labels 534K stories into 25 topic buckets. | The hacking / curiosity / off-topic mix, year by year ([report](reports/topic_mix.md)) |
| **The Judge** | It reads **every story with ≥200 points from 2006 to today** in one context (78K stories, 2.65M tokens), with deterministic mention counts. | A canonical entity catalog with aliases, races and the subjects for L1–L3. Its eras came out as calendar blocks, a weak spot. |

---

## How Savant is used

Savant does all the reading and reasoning. Claude Code (Opus 5.5) wrote and ran the harness. The rule we followed is **tag locally if you must, but reason over whole subjects** ([docs/LONG_CONTEXT.md](docs/LONG_CONTEXT.md)).

| Step | Input per call | Long-context role |
|---|---|---|
| **Judge** | 2.65M tokens: every 200+ point story, 2006 → 2026, raw, plus a deterministic count table | The whole history of HN in one context. It catalogued new things such as Jev from titles alone. |
| **L1 / L2 / L3** | 0.5–3.3M tokens per subject: all of its candidate comments from all years, raw, time-ordered, each with its thread title and parent | One read of a subject's whole history. The ablations below show where that matters. |
| **New to the model** | 35K–826K tokens per launch (ten launches, 3.2M in all); ~152K tokens of headlines | Understanding things it was never trained on, from context alone (checked by asking it closed book) |
| **L4 (AI journeys)** | ~300K tokens: the full 2022 → 2026 AI history of up to 40 pseudonymous people | Per-person tracking, including implied references. A pipeline could do it one person at a time, so we don't count it as long-context evidence. |
| **AI Ledger** | ~150K tokens of AI-related threads | Local tagging. Threads are kept whole so that sarcasm and "it" resolve. |
| **Story labels** | 2,000 title lines per call | Local tagging, for the topic mix |

**Selection, never summaries.** When a subject's history is larger than 3.3M tokens, it's cut down deterministically: keyword and cue matching, then even thinning over time. No model-written summary ever feeds a reasoning step.

**We tested whether it needs long context, and report what we found** ([JUDGES.md](JUDGES.md) §1). We ran the same instructions on time-chunked input (map-reduce), with vector retrieval (local `bge-small` embeddings), and on full context:
- **Full context beats time-chunking on every task** ([L1](reports/ablation.md), [L2](reports/ablation_l2.md), [L3](reports/ablation_l3.md), [L3 stress test](reports/ablation_l3_stress.md)).
- **Retrieval matches it at reaching old outcomes (L1) and at checking an issue's status (L2)**, once it's told what to look for. Full context is better at judgment: picking real forecasts, and noticing when they failed.
- **Which changes of mind lasted (L3) needs the whole history in one view, but not long context.** 58% of chunked flips reverse within six months, and a filter can't fix that. But a 100K read of all 20 years, random or search-picked, did as well as full context: its flips last, and it agrees with full context within three months (23% random, 23% search-picked) as often as full context agrees with its own rerun (23%).

**What it cost:** 2,958 Savant calls, 470M input tokens and 95M output tokens, for **$91.64 at list price**. That's about $3,660 at Opus 5.5 prices, and all but the last $0.04 ran in the free period ([reports/cost.md](reports/cost.md)).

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
        ├─ hns ablation run | l2-run | l3-run   the same L1/L2/L3 tasks chunked and with vector RAG, for comparison
        ├─ hns l4 build / run / report      per-person AI journeys (pseudonyms, batches of ≤40) → talk vs. walk, k ≥ 20
        ├─ hns aipulse / aipulse-launches   AI Pulse aggregates (hashed authors, k ≥ 20) and launch markers
        ├─ hns newtech build / run / discover   Jev from HN alone; new AI things from headlines, no name list
        ├─ hns newtech subjects             nine more deep dives (GPT-6, Gemini 4, …) + a closed-book question each
        ├─ hns newtech closedbook           control: Jev and all 200 discovered names with no HN text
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

## Run it on your own subject

The long-context tasks ask three questions of one subject's whole history: did HN call it (L1), what never got fixed (L2), and when did HN change its mind (L3). [`dataset/catalog/catalog.json`](dataset/catalog/catalog.json) is the subject list our runs used: 58 subjects and 176 entities, with their matching rules. To ask the same questions about something else, copy it and add an entity and a subject. For example, Godot isn't in it:

```jsonc
// add to "entities"
{"id": "godot", "name": "Godot", "kind": "framework", "disambiguation": "Godot = the open-source game engine, not the play.",
 "aliases": ["godot", "godot engine"], "case_sensitive_aliases": [], "exclude_phrases": ["waiting for godot"]}
// add to "subjects"
{"subject_id": "godot", "name": "Godot", "entity_ids": ["godot"], "tasks": ["L1", "L2", "L3"], "sub_questions": [],
 "why": "An open-source game engine HN has followed since 2014."}
```

Some entities already exist without a subject of their own, such as Zig and htmx. For those, a subject is enough. Then, after the data steps in [Run it](#run-it):

```sh
uv run hns lc mentions my_catalog.json                                       # keyword pass over 20 years, no model call
uv run hns lc build my_catalog.json --task L3 --subjects godot               # the raw dossier, in time order; prints its size
uv run hns lc run   my_catalog.json --task L3 --subjects godot --dry-run     # token estimate
uv run hns lc run   my_catalog.json --task L3 --subjects godot               # one Savant call
```

The result lands in `runs/longctx/my_catalog/L3/godot.json`. You need your own `SUBQ_API_KEY`. A dossier is capped at about 3.3M tokens and thinned evenly over time if it's bigger, never summarized. Our biggest call (3.27M tokens) cost $0.34 at list price.

A new question is a code change, not a setting. Add an instruction block, a parser and a dossier recipe next to L1–L3 in [`src/hns/passes/longctx.py`](src/hns/passes/longctx.py).

## Repo map

| Path | What |
|---|---|
| `src/hns/client.py` | Savant client: raw SSE streaming, retries, ledger |
| `src/hns/runner.py` | Pipelined runner: a limiter on calls in flight, tokens in flight and input tokens per minute |
| `src/hns/pack.py`, `clean.py`, `dossier.py` | Threads, items, keyword mentions, alias sanitizer |
| `src/hns/passes/` | `judge`, `longctx` (L1–L3), `ai_ledger`, `labels`, `p1_discover` (piloted, then dropped) |
| `src/hns/prompts/`, `schemas/` | Versioned prompts and output formats |
| `src/hns/guards.py` | Politics and username rules |
| `src/hns/aipulse.py`, `topicmix.py` | AI Pulse and topic-mix aggregates, launch markers |
| `src/hns/ablation.py`, `ablation_l2.py`, `ablation_l3.py` | The chunked and RAG comparison arms, and their scoring |
| `src/hns/l4.py`, `newtech.py` | Per-person AI journeys; new-thing discovery, ten deep dives and the closed-book control |
| `src/hns/hired.py` | The Misc tab's "who got hired through HN?" (`hns hired build/run/publish/site`) |
| `src/hns/waves.py` | The Misc tab's waves: one Savant read of every popular title names the waves, then every title is tagged (`hns waves fetch/build/discover/run/publish`) |
| `src/hns/onestar.py` | The Misc tab's "1-star review" headlines (`hns onestar fetch/build/run/publish`) |
| `src/hns/pelican.py` | A small bonus on the site (`hns pelican build/run/publish`). Find it from the footer. |
| `dataset/` | The results as CSV and JSON, CC BY 4.0 ([README](dataset/README.md)); built by `scripts/export_dataset.py` |
| `site/` | The results page (`page.html` + `data/*.json`) and its link-preview image `og.png` |
| `scripts/race_ai.py`, `scripts/cards.py`, `scripts/walkthrough.py` | The AI race video, the share images and a scrolling walkthrough of the site (numbers read from `site/data`) |
| `.github/workflows/pages.yml` | Publishes `site/` to GitHub Pages on every push that changes it |
| `docs/` | SPEC, PLAN (with the engineering log), LONG_CONTEXT, AI_PULSE |
| `reports/` | Measured findings: API probe, pilots, estimates, topic mix |
| `JUDGES.md` | For the contest judges |
| `SAVANT_FIELD_NOTES.md` | Measured limits, errors, server faults, speed and caching, plus our own mistakes |

## Data and attribution

- Data: [open-index/hacker-news](https://huggingface.co/datasets/open-index/hacker-news) (ODC-By), plus the official [Hacker News API](https://github.com/HackerNews/API) for Aug 22 → Dec 10, 2026.
- Content © its authors on Hacker News / Y Combinator. Quotes in videos are ≤20 words, linked to the item, and credited "HN comment, <month year>".
- Raw data, windows, run outputs and the author-hash table are never committed (`data/`, `runs/` are git-ignored).

## License

- Code: [MIT](LICENSE).
- [`dataset/`](dataset/): [CC BY 4.0](dataset/LICENSE). Credit "HN Hindsight dataset, github.com/rage-engage/hn-hindsight".
- HN comments quoted anywhere in this repo belong to their authors. Each quote links to the original item.

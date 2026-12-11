# For the judges

You score four things: **use of long context, technical execution, usefulness and originality**. You also set a bar: *"If your project would work just as well on a small context model, it won't win."* This page answers each one with evidence you can check. The README explains what the project is, and [JOURNAL.md](JOURNAL.md) records how it was built.

> **Status (Sat Dec 12, 00:35 JST):** L1 is done ([reports/l1_did_hn_call_it.md](reports/l1_did_hn_call_it.md), with a hand audit in [reports/l1_audit.md](reports/l1_audit.md)). 25 subjects passed our quality guard; 2 are queued for a re-run. L2 is half done and L3 is next. The ablation is running. A browsable results page is built from `site/`. The ablation numbers will be filled in below before the Dec 15 deadline. Placeholders are marked ⏳.

---

## 1. Use of long context: why this needs Savant

The core idea is that **every reasoning step gets one subject's complete history in one context**: raw comments in time order, from 2006 to 2026. It's never split by time and never summarized. Several of the questions we ask can only be answered by seeing both ends of a long history at once:

| Task | Context per call | Why a short-context model with retrieval fails |
|---|---|---|
| **Judge** | 2.65M tokens: every story with ≥200 points, 2006 → Dec 2026 (78,350 lines), plus a deterministic count table | HN's eras, races and surprises are properties of the whole timeline. A chunk sees one era; retrieval needs a query, and the question is "what's interesting?" |
| **L1: Did HN call it?** | 0.5–3.3M tokens per subject: every prediction-like comment, every look-back, and the later outcome discussion | A 2013 prediction and the 2020 comment that settles it are years apart and share no wording. To retrieve the outcome you'd need to know the outcome already. |
| **L2: What was never fixed?** | Up to 3.3M tokens of complaints and requests per subject, all years | Absence only shows against the full history. A chunk can't tell "fixed" from "not discussed in this chunk." |
| **L3: When did HN change its mind?** | Up to 3.3M tokens: the top threads of every quarter | A flip is a relationship between periods. It isn't in any single chunk. |
| **L4: AI switching journeys** | ~3.4M tokens: the complete 2022 → 2026 AI history of a batch of pseudonymous authors | "Thinking of leaving" (2023) → "came back" (2025), plus implied references ("like I said last year"). |

**Measured on the finished L1 run: how far apart the two ends really were.** There are 940 predictions that Savant judged against later HN comments (25 subjects, inputs of 0.08–3.0M tokens, median 0.96M). For each one, we measured where the prediction and its farthest cited outcome sat **inside the same context**:

| | Median | 75th pct | Share ≥100K tokens apart | ≥500K | ≥1M |
|---|---:|---:|---:|---:|---:|
| Distance in the context | 307K tokens | 614K tokens | **77%** | 36% | 14% |
| Distance in time | 4.1 years | 7.6 years | | ≥5 y: 41% | ≥10 y: 16% |

So in 3 of 4 cases, a 100K-token window can't hold both the claim and its outcome. In 14% of cases, even a 1M-token window can't. For example, a Feb 2010 comment ([1136790](https://news.ycombinator.com/item?id=1136790)) said that unless Git fixed its usability, "it won't be Git it'll be Mercurial or SVN-DVCS or something new." Savant judged it `came_false`, citing comments from 2012, 2013, 2019 and 2026: a migration story, a "git has won" debate, "why Mercurial failed", and a 2026 "Git won the war". The outcome is spread across 16 years of the dossier, not one passage a retriever could fetch. Every number above uses outcome evidence that's at least **90 days** after the prediction. 67 verdicts whose only "outcome" was a quick reply were moved to `too_soon` and excluded.

**We measure the gap rather than only claiming it.** The ablation harness ([docs/LONG_CONTEXT.md](docs/LONG_CONTEXT.md) §7) runs the same instructions three ways:
- **chunked:** 100K time slices, then a merge call
- **vector RAG:** local `bge-small` embeddings, top-k up to 100K
- **full context**

It runs on gold sets of predictions, issues and journeys. ⏳ *Results in `reports/ablation.md`, with a "what chunking missed" chart and three side-by-side examples.*

**Where long context isn't used, we say so.** The AI Ledger (per-comment AI usage) and the story labels are local tagging over 40–150K-token inputs. They feed the charts. The reasoning that makes the project long-context happens in the Judge and in L1–L4.

## 2. Technical execution

- **The data is complete and current.** That's 50.8M items: the Hugging Face dump through Aug 21, plus our own backfill of 1.45M items from the official HN API through Dec 10. The backfill is resumable, in 20K-id chunks.
- **Selection is deterministic; no summaries.** Dossiers are built by DuckDB keyword and cue matching over 20 years of clean text. One keyword pass over all of HN for 236 entities takes ~4 min. Oversized dossiers are thinned evenly over time, never summarized.
- **Integrity checks in code:**
  - Every cited ID must exist in the context.
  - L1 outcome evidence must be **newer** than the prediction, since HN IDs grow with time. Otherwise the verdict becomes `model_knowledge` and is excluded from headline numbers.
  - **A hand audit of 40 random L1 verdicts** ([reports/l1_audit.md](reports/l1_audit.md)): 26 supported by the cited comments, 4 right in direction but wrong in strength, 5 not really forecasts, and 5 wrong. Verdicts backed only by story titles were the weak spot (3 of 7 wrong), so the report gives the hit rate with and without them: 55% and 57%.
  - **A quality guard on every long-context output.** An output is set aside and re-run if more than 10% of its cited ids aren't in the dossier, or if it shows under 1,000 reasoning tokens on more than 200K input. It caught a retry that answered a 1.5M-token dossier in 105 s, with 30 invalid ids.
  - Aliases go through a documented sanitizer. Before it, "do" counted as DigitalOcean in 6.3M items; see the journal.
- **Content rules enforced in code, not just in prompts:**
  - Politics, including tech policy, is count-only.
  - No usernames anywhere.
  - AI Pulse counts people only via HMAC hashes, with k ≥ 20 per published number.
- **Harness:**
  - Every call is streamed, retried with backoff and logged with its token, latency and cost fields (`runs/ledger.jsonl`, `hns cost`).
  - A pipelined runner respects SubQ's measured limits: 10 calls in flight, 5M input tokens per minute, 5M in flight.
  - Every pass prints a dry-run estimate first.
  - Outputs are atomic, resumable and idempotent.
  - 23 unit tests, including a byte-for-byte golden test of the packer, plus golden evals for the extraction prompts (`hns eval p1|ai`).
- **Measured, not assumed.** Every design choice came from a measurement: window size, cache layout, output speed, record format. See [reports/api_probe.md](reports/api_probe.md), [reports/pilot_p1.md](reports/pilot_p1.md) and [reports/pilot_longctx.md](reports/pilot_longctx.md).

## 3. Usefulness

- **For anyone who reads HN:**
  - a searchable record of what the community predicted and how it turned out;
  - the issues that have gone unfixed for 10+ years;
  - when consensus flipped on a technology, and why.

  Every claim links to the HN comments behind it.
- **For people building with AI:** AI Pulse is weekly "Steam charts" of which assistants HN commenters say they use, how they feel about them, and who's switching or locked in. It covers every major provider under the same rules.
- **For SubQ:** a reusable pattern for "**reason over a whole corpus by subject**": deterministic selection into full-history dossiers, then one long call per subject, with evidence IDs and ablations. It works for any archive with timestamps and IDs: support tickets, mailing lists, issue trackers, chat logs.

## 4. Originality

- **Prediction accountability at community scale.** We check 20 years of HN predictions against what HN itself later said, with citations on both ends.
- **"Never fixed" as a measured artifact.** Each issue gets a canonical form with first-seen and last-seen dates, and a status backed by evidence.
- **Bar-chart races, multi-scale charts and topic mix** chosen and paced by a model that has read the whole history. ⏳ videos
- **A Judge that refused to make things up.** It was asked to pick races from 75K raw story titles. It returned nothing and said it couldn't count mentions by eye without fabricating. We gave it deterministic count tables, which the spec had called for, and it then produced grounded races and hypotheses. That exchange is in the journal, and we think it's a good sign for Savant.

---

## Check it yourself

```sh
uv run hns status                      # progress per pass
uv run hns cost                        # every Savant call: tokens, cached, reasoning, list $, Opus-equivalent $
cat reports/pilot_longctx.md           # L1–L3 pilot with ids you can open on news.ycombinator.com/item?id=<id>
uv run pytest
```

Full L1 results: **[reports/l1_did_hn_call_it.md](reports/l1_did_hn_call_it.md)**. It has 940 judged predictions, the hit rate by the Judge's eras and by subject, the longest-range calls with links, and Savant's one-line verdict per subject. Rebuild it with `uv run hns lc report runs/judge/v1_curated.json --name v1_ge200_run1` (no model call).

Pilot examples with IDs to open:
- **IPv6, issue "fixed": HN itself only got IPv6 in Jan 2024.**
  - [9816503](https://news.ycombinator.com/item?id=9816503) (2015): "Off topic, but considering HN uses Cloudflare, why isn't it IPv6 enabled?"
  - [12900156](https://news.ycombinator.com/item?id=12900156) (2016): "and yet news.ycombinator.com is still not IPv6 enabled..."
  - [39100803](https://news.ycombinator.com/item?id=39100803) (2024): "I'm surprised it just got implemented!"
- **Quantum computing, prediction "came true": symmetric crypto stays safe with doubled key sizes.**
  - [5697919](https://news.ycombinator.com/item?id=5697919) (2013), backed by [15673091](https://news.ycombinator.com/item?id=15673091) (2017) and [21984862](https://news.ycombinator.com/item?id=21984862) (2020).

## Notes for the Savant team

These are things we measured while building, offered in case they help. The full record of limits, errors, server faults, speed and our own mistakes is in **[SAVANT_FIELD_NOTES.md](SAVANT_FIELD_NOTES.md)**.

1. **Output speed sets the pace.** We saw ~55–180 tokens/s per call, and reasoning was 60–90% of output. Reasoning didn't respond to `reasoning_effort` (`low`, `minimal`), `reasoning.max_tokens` or `thinking.budget_tokens`. A working reasoning budget would let bulk tagging run several times faster.
2. **Reasoning streaming is intermittent.** With `json_schema` it was never streamed (29 of 29 calls). Without a schema it streamed in only 33 of 117. So long calls often send nothing for minutes, and requests are cut at ~30 min (our 2.6M-token Judge ended at 1,803 s with no `[DONE]`). Streaming reasoning always, or a keep-alive, would help.
3. **Caching needs the document in its own message.** Window plus instructions in one message got 0 cached tokens. System, then user(document), then user(instructions), plus `prompt_cache_key`, gets full hits. Worth a line in the docs.
4. **Five server events (Dec 11, 15:48 → 23:52 JST) ended a subset of open streams with `[DONE]` and no usage or `finish_reason`.** That was 18 streams in all, 2–5 per event, while 5–8 others stayed up. 17 came back empty; one had already sent a line of content, so it looked like a short answer. Clients that treat `[DONE]` as success will silently record empty or truncated results. We now require usage and `finish_reason` on every call.
5. **The refusal in §4 was the right call.** A model that says "I'd be guessing" instead of inventing numbers is what you want for document intelligence.

---

*Built by Gio with Claude Code (Opus 5.5) as the engineer and SubQ Savant as the reader. Data: open-index/hacker-news (ODC-By) and the official HN API.*

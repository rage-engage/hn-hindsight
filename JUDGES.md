# For the judges

You score four things: **use of long context, technical execution, usefulness and originality**. You also set a bar: *"If your project would work just as well on a small context model, it won't win."* This page answers each one with evidence you can check. The README explains what the project is, and the [progress log in docs/PLAN.md](docs/PLAN.md#progress-log) records how it was built, corrections included.

> **Status (Sun Dec 13, 09:45 JST):** All Savant passes are done, including L4 (per-person AI journeys, [reports/l4_journeys.md](reports/l4_journeys.md)). L1–L3 cover 113 subject runs: 991 judged predictions, 1,147 long-running issues and 180 opinion flips. AI Pulse covers 611K AI comments by ~80K people ([reports/ai_pulse.md](reports/ai_pulse.md)). The site is in `site/`. **Ablations on L1, L2 and L3** (§1): full context beats time-chunking everywhere. Retrieval matches it at reaching old outcomes and checking issue status. Which changes of mind lasted (L3) needs the whole history in one view, but a late stress test showed a 100K sample of all 20 years does that as well as full context. So the claims we make are narrower: never read history in time slices, and one long call judges predictions best. Not "a short-context model can't do this". Placeholders are marked ⏳.

---

## 1. Use of long context: why this needs Savant

The core idea is that **every reasoning step gets one subject's complete history in one context**: raw comments in time order, from 2006 to 2026. It's never split by time and never summarized. Several of the questions we ask can only be answered by seeing both ends of a long history at once:

| Task | Context per call | Why a short-context model with retrieval fails |
|---|---|---|
| **Judge** | 2.65M tokens: every story with ≥200 points, 2006 → Dec 2026 (78,350 lines), plus a deterministic count table | HN's eras, races and surprises are properties of the whole timeline. A chunk sees one era; retrieval needs a query, and the question is "what's interesting?" |
| **L1: Did HN call it?** | 0.5–3.3M tokens per subject: every prediction-like comment, every look-back, and the later outcome discussion | A 2013 prediction and the 2020 comment that settles it are years apart. Retrieval *can* bridge that once it's told what to look for (below). Where full context wins is in picking the real forecasts and in finding the ones that failed. |
| **L2: What was never fixed?** | Up to 3.3M tokens of complaints and requests per subject, all years | We expected absence to need the full history ("a chunk can't tell fixed from not discussed"). **The ablation only partly backs that**: chunking recovers about two thirds of the issues, and retrieval, once handed the issue list, judges status as well as full context (below). |
| **L3: When did HN change its mind?** | Up to 3.3M tokens: the top threads of every quarter | A flip is a relationship between periods, so it needs the whole timeline in one view. **But not 3M tokens of it:** time slices can't tell a lasting change of mind from a swing, while a 100K sample of all 20 years can, about as well as full context (below). |
| **L4: AI switching journeys** | ~3.4M tokens: the complete 2022 → 2026 AI history of a batch of pseudonymous authors | "Thinking of leaving" (2023) → "came back" (2025), plus implied references ("like I said last year"). |

**Measured on the finished L1 run: how far apart the two ends really were.** There are 991 predictions that Savant judged against later HN comments (27 subjects, inputs of 0.08–3.0M tokens, median 0.96M). For each one, we measured where the prediction and its farthest cited outcome sat **inside the same context**:

| | Median | 75th pct | Share ≥100K tokens apart | ≥500K | ≥1M |
|---|---:|---:|---:|---:|---:|
| Distance in the context | 282K tokens | 613K tokens | **77%** | 35% | 13% |
| Distance in time | 4.1 years | 7.5 years | | ≥5 y: 40% | ≥10 y: 15% |

So in 3 of 4 cases, a 100K-token window can't hold both the claim and its outcome, and in 13% of cases even a 1M-token window can't. That defeats time-chunking, but as the ablation below shows, it doesn't defeat retrieval. For example, a Feb 2010 comment ([1136790](https://news.ycombinator.com/item?id=1136790)) said that unless Git fixed its usability, "it won't be Git it'll be Mercurial or SVN-DVCS or something new." Savant judged it `came_false`, citing comments from 2012, 2013, 2019 and 2026: a migration story, a "git has won" debate, "why Mercurial failed", and a 2026 "Git won the war". The outcome is spread across 16 years of the dossier. Distance alone doesn't prove the case, though: in the ablation below, the chunked and RAG arms got this one right too. Every number above uses outcome evidence that's at least **90 days** after the prediction. 74 verdicts whose only "outcome" was a quick reply were moved to `too_soon` and excluded.

**We measured the gap, and on L1 it isn't where we expected it to be.** The ablation ([reports/ablation.md](reports/ablation.md), `hns ablation`) ran the L1 task four ways. It used 4 subjects (Git and VCS migrations, cloud hosting costs, SQLite, open-weight models; 0.5–1.1M tokens each), with the same model, effort, output format and 90-day evidence rule:

| Arm | Judged | Settled by evidence ≥5 years later | Full context's ≥5-year calls also settled | Hand-verified calls also judged the same |
|---|---:|---:|---:|---:|
| **C. Full context**, one call per subject | 151 | 68 | – | – |
| **A. Chunked**: ~100K-token time slices, then a merge call | 280 | 7 | 29 of 68 | 2 of 12 |
| **B. Vector RAG**, handed C's predictions: ~16K tokens of the most similar later comments each (local `bge-small`) | 149 | 68 | 65 of 68 | 6 of 12 |
| **D. Chunked finds, RAG judges**: A's predictions, judged the way B does. Nothing comes from the full-context run | 501 | 143 | 39 of 68 | 6 of 12 |
| **E. Same as D, but the judge may answer "not a forecast"** | 413 | 119 | 33 of 68 | 4 of 12 |

What it shows:
- **Full context beats chunking alone clearly.** Chunking finds *more* predictions, including 62% of C's. But each slice can only see about a year ahead, so the median prediction-to-evidence gap is 0.8 years, against 2–9 years for full context. Chunking settled 7 predictions with evidence ≥5 years out; full context settled 68.
- **Retrieval closes that gap.** Handed a prediction, RAG found later evidence for 65 of full context's 68 long-range calls and agreed on direction 78% of the time (arm B).
- **Retrieval softens refutations.** On the same predictions, when full context found one `came_false`, RAG agreed only 9 of 21 times and called most of the rest `partly`. When full context found one `came_true`, RAG agreed 24 of 32 times. That fits how similarity search works: the comments most similar to a prediction tend to repeat it, not refute it. Across the arms, full context calls 16% of its verdicts `came_false`; the retrieval arms call 5–9%.
- **A short-context pipeline that has to find the predictions itself gets more volume, but less of what matters.** Chunking finds the predictions and RAG judges them (arm D): 129 calls of ~100K tokens, 3.6× C's input tokens, about $1.37 at list price. It settled 143 predictions with evidence ≥5 years later, against full context's 68. But it missed 29 of those 68, including the oldest in every subject, because the slices never surfaced them ("What chunking missed" in the report).
- **Most of its extra volume isn't real.** We hand-checked 15 of D's extra long-range verdicts ([reports/ablation_audit_D.md](reports/ablation_audit_D.md)). Only 4 were supported; 8 weren't forecasts at all. In the 40-item audit of full context, 26 were supported and 5 weren't forecasts. Arm E gave the judge a "not a forecast" option, since D's prompt (reused from B) had none. E rejected 14% of the predictions overall, but only 3 of the 8 we had flagged, so the noise mostly stayed (119 long-range verdicts against D's 143).
- **What this means for L1.** Long context isn't needed to *reach* old outcomes. Retrieval does that once it knows what to look for. Full context is better at the judgment: which comments are real forecasts, and which ones failed. The evidence is 4 subjects plus a 15-item hand check by an auditor (Claude Code) who knew which arm each verdict came from.

**L2 ("what was never fixed?") has the same pattern** ([reports/ablation_l2.md](reports/ablation_l2.md), [hand check](reports/ablation_l2_audit.md)). We ran 4 subjects (cloud hosting costs, VCS migrations, web servers, single-board computers; 0.7–1.0M tokens each). There's no ground truth, so each arm is compared with full context, and the disagreements were checked by hand:

| Arm | Issues | Full context's issues found | Same status as full context | Full context's ≥10-year open issues kept open |
|---|---:|---:|---:|---:|
| **C. Full context**, one call per subject | 107 | – | – | 33 |
| **A2. Chunked**: ~100K slices, then a merge | 139 | 64–82 of 107 | 39 of 64 | 19–25 of 33 |
| **B2. Vector RAG**, handed C's issues: ~16K tokens of the most similar comments from any year, per issue | 106 | 106 of 107 | 71 of 106 | 32 of 33 |

(A2's issues are coarser than C's, so the matches depend on the threshold. The ranges are embedding similarity ≥0.80 and ≥0.75.)

- **Chunking gets most of it, not all.** A merge over time slices recovers 60–77% of full context's issues and keeps 58–76% of its decade-long open issues open.
- **Retrieval doesn't fail at absence the way we assumed.** We checked by hand every case where full context said an issue had *faded* and retrieval said it hadn't. Retrieval was right 8 times and full context 6, with 5 unclear. In the 8, HN was still raising the issue in 2023–2026, and full context had missed those late mentions in a 0.7–1M-token read. In one, retrieval found the comment saying the problem had been fixed. Retrieval's 6 errors all came from treating a merely similar comment as a mention.
- **So what full context does on L2** is find and merge the issues in one pass. Chunking gets about two thirds of that. Once you have the issue list, retrieval per issue checks status as well or better, because it isn't spreading attention over a million tokens.

**L3 ("when did HN change its mind?") needs the whole timeline in one view, but not long context** ([reports/ablation_l3.md](reports/ablation_l3.md), [stress test](reports/ablation_l3_stress.md)).

We first ran 6 subjects (AI coding assistants, cloud hosting costs, CSS frameworks, private messengers, VCS migrations, web servers), full context against ~100K time slices plus a merge.

| | Full context | Chunked |
|---|---:|---:|
| Flips reported | 32 | 175 |
| Full context's flips also found, within ±3 months | – | 26 (chance, from shuffled dates: 12) |
| Median time until the next flip | 2.6 years | 4 months |
| Flips reversed within 6 months | 0% | 59% |

- **Chunking finds the moments.** 26 of full context's 32 flips have a chunked flip in the same direction within three months, against 12 by chance.
- **But it can't see which ones mattered.** It reports 5× as many flips, and most reverse within months. Each slice sees local weather, and the merge call, which only sees the slices' summaries, can't rebuild the climate.
- **A simple filter doesn't fix it.** Keep only chunked flips whose new stance lasted a year or more: that leaves 29, and just 5 of them are full context's flips. Which shifts lasted is only visible across the whole history at once.

**Then we tried to break that result** ([reports/ablation_l3_stress.md](reports/ablation_l3_stress.md)). We added 6 bigger subjects (1.7–3.2M tokens), ran full context a second time with the identical prompt, and gave the same instructions two ~100K reads of all 20 years: a random sample of every quarter's comments, and the comments most similar to the subject and to opinions about it (local `bge-small`). Same model, effort and parser. Agreement is two-way: flips in the same direction within the window, as a share of both runs' flips, so extra flips count against an arm.

| Arm (12 subjects) | Flips | Median years until the next flip | Undone within 6 months | Agreement with full context, ±3 months (chance) | ±1 year (chance) |
|---|---:|---:|---:|---:|---:|
| **Full context**, one call per subject (0.5–3.2M tokens) | 57 | 2.67 | 0% | – | – |
| **Full context, run again**: the identical prompt | 58 | 2.67 | 2% | 23% (7%) | 43% (30%) |
| **Chunked**: ~100K time slices + a merge (12 subjects) | 359 | 0.33 | 58% | 18% (10%) | 25% (22%) |
| **All 20 years, random sample** to ~100K (1 in 6 to 1 in 33) | 56 | 2.0 | 2% | 23% (7%) | 42% (28%) |
| **All 20 years, another random sample** (different seed) | 57 | 2.5 | 2% | 26% (7%) | 47% (28%) |
| **All 20 years, search-picked** to ~100K | 48 | 3.0 | 2% | 23% (6%) | 51% (29%) |

- **Time-chunking is what breaks this task.** 58% of chunked flips are undone within six months. We hand-checked 12 of those short-lived flips against the comments they cite: 9 were one or two threads' tone, or a swing between different products, not HN changing its mind.
- **A 100K read of the whole history doesn't break it.** Random or search-picked, its flips hold for years, and it agrees with full context as often as full context agrees with itself: 23% of flips within three months for both 100K reads and for the rerun. One soft spot: on the six biggest subjects (1 in 17 to 1 in 33 comments kept), the search-picked read's three-month agreement fell to chance (8%), though its one-year agreement held (49%).
- **Full context's exact flip months don't repeat.** The rerun keeps the shape (median 2.67 years between flips) and often the same sequence of shifts, but only 23% of flips fall within three months of each other and 43% within a year. On the bigger subjects both runs often round a flip to a January.

So what L3 needs is one view of all 20 years. Time slices can't give that; a 100K sample can. **We no longer claim L3 needs long context.** One reason: the L3 input is already a sample (the three most-discussed threads of each quarter), and the task asks for a coarse shape. We publish the flips on the site as one reading, with this caveat, not as exact dates.

**New to the model: ten AI launches it didn't know** ([reports/new_to_the_model.md](reports/new_to_the_model.md), [reports/jev.md](reports/jev.md), and the site's "New to the model" tab).

First we found what's new without a name list. We gave Savant every 100+ point story from Jun–Dec 2026, about 4,900 headlines on every topic, and asked what in AI was new. It returned **200 new things in 21 families**: decision models, Meta's Muse line, the GPT-6 series, Gemini 4, new open-weight families, benchmarks and more. 1 cited id was invalid. **130 of the 200 have names and headlines our fixed AI keyword list doesn't match.**

Then we went deep on ten. Jev came first, because Gio asked about it. The other nine follow one rule: the most-discussed item in each of the ten biggest families. They are Claude Fable 5 / Mythos 5, GPT-5.6 / GPT-6, Gemini 4, Meta Muse, Kimi K3, Claude Cowork, ChatGPT Work, Nvidia's RTX Spark and Inkling 2. For each, one call over everything HN said about it in 2026 (35K–826K tokens, 3.2M in all, $0.35). With no web search and no list of names, it worked out:
- what each is and who made it;
- how it works;
- the family around it, such as Jev's clones (OpenJev, Kev) and rival decision APIs, or Fable 5's predecessor and point releases;
- what HN compared it to, used it for and doubted, every line citing comments.

**The control** (`hns newtech closedbook` and `subjects`, $0.012). We asked the same model about each with no documents, and told it to answer UNKNOWN unless it had specific knowledge.
- It said **UNKNOWN to 9 of the 10**, often naming what it did know instead (Kimi K2, DGX Spark, Gemini up to 3 Pro).
- **Jev** was the exception. It called Jev "an AI agent made by TypeSafe AI for tax and accounting work", with a made-up model lineup. That's wrong.
- Of all 200 discovered names, it said UNKNOWN to 199. The one it claimed, Google Antigravity, it dated to Nov 2025, so that entry probably isn't new.
- Asked its own training cutoff, it said "around March 2025", which conflicts with knowing a Nov 2025 launch, so we don't rely on the self-report.

So what it says about these ten came from the context, not from memory.

**Checks.** 7 of 715 cited ids weren't in the context and are dropped. We read the cited items for 26 lines (marked spot-checked) and corrected 3:
- Jev's WHO named a person and cited an unrelated comment;
- Claude Cowork's WHO cited an unrelated story;
- Gemini 4's WHO put Carbon's launch in November, when its thread is Oct 28.

The politics guard dropped two Claude lines about export controls. The rest is unchecked by hand. We haven't run this against chunking or RAG: the control shows the knowledge came from the context, not that one long read beats retrieval here.

It also exposed a flaw in our own pipeline. AI Pulse selected comments with a fixed list of known AI names, so it never saw Jev, while the Judge, reading everything in one context, did. That's the case for reading whole histories instead of searching for what you already know.

**What we claim, then.** Our first pitch was "a short-context model can't do this." Our ablations show that's not true across the board, so we don't claim it. What they do support:
1. Full context beats time-chunking on every measure we tried.
2. One long call per subject replaces a multi-stage pipeline (chunk, merge, then retrieve per item) with a single read, and it's better at judgment (L1: picking real forecasts and spotting failures).
3. **Read the whole history at once, never in time slices** (L3). That's what recovers which changes of mind lasted. A 100K sample of all 20 years does it as well as full context, so this is a case against chunking, not for long context.
4. Retrieval per item beats it at recalling late, sparse mentions (L2).

The best system would likely combine them: a long call to find, judge and shape the history, then targeted retrieval to check status. The Judge hasn't been ablated.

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
- **For anyone who says HN has always gone through waves:** the Misc tab measures them. Savant read the title of every popular story since 2007 in one call (about 2.2M tokens, in date order) and named the waves itself. Two follow-up calls over the same cached text added early-era waves and ruled on the ones a Dec 22 2026 thread remembered (Ruby, Go, DevOps, COVID). Then every one of 187,587 titles got a verdict in shuffled 1,000-title batches. AI peaked at 22% of popular stories in Dec 2026, 1.9× the biggest earlier wave and 2.6× COVID, and has stayed above 5% for 49 straight months. Four batches lost count of their line numbers partway through; a keyword alignment check found them and they were re-run. A hand check of 100 tags found 89 right, 5 borderline, 4 wrong and 2 political titles that the filters missed.
- **For anyone who thinks the front page has turned into a complaints desk:** the Misc tab charts the share of popular stories whose headline is a 1-star review of a company or product, 2009 to Dec 2026, with every headline linked. Savant gave a verdict on each of 192,896 titles in shuffled 1,000-title batches, so a strict or lenient call moves every year alike, then sorted each hit into complaint, news, bug report or essay. A hand check of 100 counted headlines found 82 clear, 5 borderline and 13 news reports. This is local tagging, not a long-context claim. Its story list comes from the Algolia HN API, because our dump froze points for Dec 2022–Nov 2023 and Jan–Aug 2026.
- **For job seekers:** the site's Misc tab counts the 765 HN comments that say HN got someone a job, by year and by route, each linked, and charts HN's two monthly hiring threads crossing over (since 2023, more people posting "hire me" than companies posting jobs). This is a side question done by local tagging, not a long-context claim.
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

All the results are also plain CSV and JSON in **[dataset/](dataset/)** (CC BY 4.0, no HN text, every row with its HN ids). With `dataset/catalog/catalog.json`, a clone can rebuild our subject dossiers or run L1–L3 on a subject of its own ([README](README.md#run-it-on-your-own-subject)).

Full L1 results: **[reports/l1_did_hn_call_it.md](reports/l1_did_hn_call_it.md)**. It has 991 judged predictions, the hit rate by the Judge's eras and by subject, the longest-range calls with links, and Savant's one-line verdict per subject. Rebuild it with `uv run hns lc report runs/judge/v1_curated.json --name v1_ge200_run1` (no model call).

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

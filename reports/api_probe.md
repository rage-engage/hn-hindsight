# API probe: Phase 0

Run Thu Dec 10 23:25 → Fri Dec 11 00:10 JST, against `https://api.subq.ai/v1`, model `subq-savant-1.4`.
Raw results are in `runs/probe/*.json`, and every attempt is in `runs/ledger.jsonl`.
Probe spend: 100 attempts, 20.96M prompt tokens (11.60M cached), 67K completion tokens.
That is **$1.09 at list price** (free during the contest), or $41.10 at Opus 5.5 prices.

## What changes the plan

1. **Caching needs a different prompt layout.** SPEC §5.2 puts the window and the instructions in one user message, and that layout **never gets a cache hit**. The window must be **its own first user message**, with the instructions in a second one, plus `prompt_cache_key=<window_id>`. This is now `client.window_messages()` plus `chat(cache_key=...)`.
2. **Cached tokens count toward the 5M input-tokens-per-minute limit.** Caching saves money, but it doesn't raise throughput.
3. **The rate limits are the bottleneck.** There's a 5M input tokens/min ceiling and 10 concurrent requests. One full P1 read fits in the free period. A full-window P3 per race does not (see the throughput section).
4. **Response times are long and vary a lot.** A ~200K-token uncached call waits 4–117s for the first token, and a ~1M-token call waited 98s.
5. **The dataset stops on 2026-08-22.** Sep–Nov 2026 must come from somewhere else (see the data gap section).

## Connection and models

- `GET /v1/models` lists `subq-savant-1.4` and `subq-savant-latest`, plus `subq-snap-1.1`, `1.2`, `1.3`, `-preview` and `-latest`.
- Requests go through a relay in `ap-northeast-1` (Tokyo).
- The response headers include `x-request-id` and `x-subq-relay-upstream-time-ms`.
- There are **no rate-limit headers and no `Retry-After`**, which the docs also state.

## Request options

| Check | Result |
|---|---|
| `response_format` with a strict JSON Schema | ✅ Valid JSON, exact keys, the enum respected |
| `reasoning_effort` | `low`, `medium`, `high` and `max` are accepted. The docs say `minimal`, `medium` and `xhigh` run as `low`, `high` and `max`. `none` returns 400 "Thinking cannot be disabled for this model." |
| Effort on a trivial question | No difference in reasoning tokens (45–59). This has to be compared on real windows in the pilot |
| `stream_options.include_usage` | ✅ Works, though it isn't in the docs. Usage arrives in the last chunk before `data: [DONE]` |
| Truncation (`max_tokens=40`, effort `high`) | `finish_reason=length`, **empty content**, and all 40 tokens were reasoning. Matches the docs |
| `prompt_cache_key` | Accepted (not in the docs) and used for cache routing (below) |

**Stream format:** reasoning text arrives in `delta.reasoning` and the answer in `delta.content`. Our client parses the SSE stream itself and treats a stream with no `[DONE]` as failed.

## Usage fields

All four come back:
- `prompt_tokens`
- `completion_tokens`, which includes reasoning
- `prompt_tokens_details.cached_tokens`
- `completion_tokens_details.reasoning_tokens`

## Caching

**Layout test.** Each case uses a fresh ~100K-token prefix: one call, a 15s wait, then a second call with a different instruction.

| Layout | 2nd call `cached_tokens` |
|---|---|
| System + **one** user message (window + instructions), as in SPEC §5.2 | **0** |
| Window inside the **system** message, instructions as the user message | **0** |
| System + **user(window)** + **user(instructions)** | **101,376 / 101,442** ✅ |
| The exact same request twice | 101,504 / 101,542 ✅ |
| One user message + `prompt_cache_key` | 101,632 / 101,712 ✅ |

**Interpretation:** the cache works by matching the start of the token stream, in blocks of 128 tokens. But a request only finds the cache if it is routed to the same server. Routing seems to be keyed on the **first user message**, or on `prompt_cache_key` when one is sent.
**Decision:** use both the split layout and `prompt_cache_key=<window_id>`.

**Concurrent calls on the same new prefix** (~200K tokens, split layout + key):

| Pattern | Cached tokens |
|---|---|
| 3 sent at the same moment | 122,752 / 0 / 8,192 (partial and unreliable) |
| 1 call, then 2 at once after it finished | 0 → 203,008 and 203,008 ✅ |

The cache fills while the first call is reading its input. So the AI Ledger shards should go out **after P1's first token arrives** (its input has been read by then), not at the same time as P1.

**Lifetime** (~200K tokens; gap measured since the previous call finished):

| Gap | Cached |
|---|---|
| 0 s | 203,136 / 203,256 ✅ |
| 60 s | 203,136 ✅ |
| 5 min | 203,136 ✅ |
| 15 min | 203,136 ✅ |
| 30 min | not measured: the Mac went to sleep during the wait (see below) |

A cached prompt is reused after at least 15 minutes, which is plenty for running the AI Ledger right after P1 on the same window.

**The Mac sleeps with the lid closed on battery, even under `caffeinate`.** It slept from 00:03 to 07:30 JST because the lid was closed on battery power ("Clamshell Sleep" in `pmset -g log`), and `caffeinate -dimsu` couldn't stop it. For multi-hour runs, keep the Mac **plugged in with the lid open**. Alternatively, run `sudo pmset -a disablesleep 1` for the duration of the run and undo it afterward with `sudo pmset -a disablesleep 0`. The runner must also survive dropped streams after a wake (it retries, and all outputs are resumable).

## Rate limits

**Documented** at docs.subq.ai/using-the-api/rate-limits, per organization:

| Limit | Value |
|---|---|
| Requests | 250/min |
| Tokens | 5.5M/min |
| Input tokens | **5M/min** |
| Output tokens | 500K/min |
| Concurrent requests | **10** |
| Concurrent input tokens | **5M** |

- The per-minute limits reset at the start of each clock minute.
- Each request is checked against an estimate of its tokens when it arrives, so a large request can be refused before it runs. A refused request isn't charged.
- Higher limits require contacting support.

**Concurrency ramp** (distinct, uncached prefixes of ~200K tokens; 429s are not retried):

| Concurrent | OK | 429s | Wall time | Input tokens/min | Time to first token, median / max |
|---|---|---|---|---|---|
| 1 | 1 | 0 | 60.5 s | 0.20M | 60.5 / 60.5 s |
| 4 | 4 | 0 | 111.6 s | 0.44M | 44.3 / 111.6 s |
| 8 | 8 | 0 | 53.2 s | **1.83M** | 30.9 / 53.1 s |
| 16 | 10 | **6** | 141.3 s | 0.86M | 116.7 / 141.2 s |

- The 6 failures were 429 "Concurrent requests limit exceeded", which **confirms the limit of 10**.
- Identical calls range from 4 to 117 s, so time is dominated by waiting on their side, not by our input size.

**Do cached tokens count toward the input-tokens limit?** One ~1M-token prefix was warmed. Then 9 calls on it were fired at once at the start of a clock minute.
- 4 succeeded, every token a cache hit (4.06M).
- The other 5 got 429 "**Input tokens per minute limit exceeded**".
- **Yes: cached tokens count toward the 5M/min limit.**

## Token count calibration

On crudely cleaned HN text in the `#C id ^parent | text` format, **our tiktoken `o200k_base` estimate ÷ Savant's `prompt_tokens` = 0.977**. It was stable across 23 calls (0.975–0.977). So Savant counts about 2.4% more than our estimate. That's within the 5% tolerance; we'll re-check on the real packed windows in Phase 1.

**Fixed overhead:** a 6-word prompt bills about 36 tokens.

## Throughput, and what it means for the plan

Archive size, estimated from the raw Parquet files (characters ÷ 4.2, plus a per-line header):
- **~4.5B tokens** through 2026-08-22, about **4.65B** with Sep–Nov added.
- About **2.65B** of that is from 2020 onward.
- The packer will give the real number.

The ceiling is 5M tokens/min, cached or not: 300M per hour, 7.2B per day **at 100% use**. Since we can't use 100%, the realistic column assumes about 65%.

| Pass as specified | Tokens counted against the limit | Hours at the ceiling | ~65% use |
|---|---|---|---|
| P1, every window | ~4.65B | 15.5 h | ~24 h |
| AI Ledger, 2–3 full-window calls per 2020+ window | 5.3–8B | 18–27 h | 27–41 h |
| P3, full window per race | ~4.65B per race | 15.5 h per race | ~24 h per race |
| L1–L4 + ablations (LONG_CONTEXT §9) | ~1B | ~3.5 h | ~5 h |

- **Window size matters for throughput.** Only 5M input tokens can be in flight at once. With 3.4M-token windows, only **one** call runs at a time, and each takes minutes (98 s just to read 1M tokens). Smaller windows (~0.5M) let 10 calls run in parallel and get close to the ceiling. P1 is only local tagging (LONG_CONTEXT §3), so smaller windows don't cost quality.
- **The AI Ledger should read only AI threads.** A keyword pre-filter over whole threads, instead of re-sending the full window 2–3 times, cuts its cost several times over.
- **P3 needs a cheaper design.** Re-reading the whole archive per race doesn't fit. The alternative is to pick candidate comments deterministically per race (alias regex, plus each comment's parent and story title), then have Savant judge those by subject (LONG_CONTEXT §3).

## Data gap

- The HF dataset `open-index/hacker-news` **stopped updating on 2026-08-23**. The last complete month is **2026-07**, and `data/2026/2026-08.parquet` ends on 2026-08-22.
- The dataset's upstream, the ClickHouse playground at `sql-clickhouse.clickhouse.com`, has everything through today:

  | Month | Items |
  |---|---|
  | Jul | 389,017 (HF's `stats.csv` says 388,913) |
  | Aug | 386,437 |
  | Sep | 399,726 |
  | Oct | 405,419 |
  | Nov | 387,163 |

- But the public `demo` user caps each query at **10K rows** and each hour at **60K rows**. The ~1.6M missing rows would take about 26 hours. 100K rows of 2026-09 are already saved in `data/raw/backfill/`.
- The other option is the official HN Firebase API, which has no documented rate limit: about 1.3M item requests (ids 49,395,221 → ~50.71M), roughly 30–60 minutes at moderate concurrency.

## Added Dec 11 (pilot)

- **Requests are cut at ~30 min.** A Judge call (2.6M input, `effort=max`, strict `json_schema`) ended at 1,803 s with no `[DONE]`. It's not yet known whether the limit is on total time or on silence. With `json_schema`, reasoning is never streamed (29/29 calls; time to first token equals time to first content). Without a schema it streamed in only 33 of 117 calls. So the connection is often silent the whole time the model reasons, and the dependable fix is keeping each call well under 30 min. See `SAVANT_FIELD_NOTES.md`.
- **Output speed per call:** ~55–180 tokens/s, counting reasoning. Reasoning is 60–90% of output and doesn't respond to `effort` (`low`/`minimal`), `reasoning.max_tokens` or `thinking.budget_tokens`. Details in `reports/pilot_p1.md`.

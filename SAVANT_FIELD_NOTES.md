# Savant field notes

This is what we measured while building on SubQ Savant (`subq-savant-1.4`, `https://api.subq.ai/v1`), Dec 10–11, 2026, during the contest's free week. It covers limits, errors, server faults, speed, caching and model behavior, plus the problems we ran into elsewhere and our own mistakes. We record it to be transparent and in case it helps SubQ and other builders.

**Sources.**
- Every API attempt is a line in `runs/ledger.jsonl`: tokens, cached, reasoning, time to first token, time to first content, latency, HTTP status and error text.
- Phase 0 probe results are in `runs/probe/*.json` and [reports/api_probe.md](reports/api_probe.md).
- The pilots are in [reports/pilot_p1.md](reports/pilot_p1.md) and [reports/pilot_longctx.md](reports/pilot_longctx.md).

Numbers are as measured at the time written (first version Fri Dec 11 16:45 JST; §2 updated Sat Dec 12 00:10 JST) and will be updated as the run continues.

---

## 1. Limits

| Limit | Documented (docs.subq.ai) | What we saw |
|---|---|---|
| Concurrent requests | 10 per org | **Confirmed.** In a ramp test with 16 calls at once, 10 ran and 6 got `429 Concurrent requests limit exceeded` |
| Input tokens per minute | 5M per org, resets each clock minute | **Confirmed, and cached tokens count.** We warmed a 1M prefix and fired 9 calls: 4 ran, all fully cached, and 5 got `429 Input tokens per minute limit exceeded`. Caching cuts cost, not throughput |
| Input tokens in flight | 5M | **Confirmed, Dec 13, by our own mistake.** We raised our client's in-flight cap to 16M for the L4 run. Calls beyond ~5M of open input got `429 Concurrent input tokens limit exceeded`, and 6 retries over ~3 min didn't help, because the accepted calls held the budget for 15+ minutes. The refused batches were rerun under a 4.5M cap |
| Output tokens per minute | 500K | Never close. Our account-wide peak was ~46K/min (see §3) |
| Requests per minute | 250 | Never close |
| Context | 4,194,304 tokens; input + `max_tokens` must fit | Largest input: 2.79M tokens (L3 editor-wars), fine |
| **Request duration** | not documented | **A request is cut at ~30 min.** A 2.6M-token Judge call ended at **1,803 s** with no `[DONE]` |
| Rate-limit headers / `Retry-After` | none (documented) | None. Backoff has to be blind |

## 2. Errors and server faults

All 273 attempts, Dec 10 23:25 → Dec 11 16:45 JST:

| Count | What | When | Cause | Our handling |
|---|---|---|---|---|
| 6 | `429 Concurrent requests limit exceeded` | Phase 0 ramp test | Deliberate: 16 calls at once | Runner caps at 9 calls in flight |
| 5 | `429 Input tokens per minute limit exceeded` | Phase 0 | Deliberate: 9 × 1M cached | Runner tracks input tokens sent in the last 60 s (cap 4.8M) |
| 1 | `400 Thinking cannot be disabled for this model.` | Phase 0 | `reasoning_effort: "none"` | Documented behavior |
| 1 | Stream ended without `[DONE]` after **1,803 s** | 15:22 | ~30-min request cutoff (§1) | Judge split into two shorter calls |
| 1 | Stream ended without `[DONE]` after **1,801 s** | 17:44 | ~30-min cutoff again, on a 150K-token AI Ledger call that ran long | The client retried it, and the retry succeeded |
| 1 | Stream ended without `[DONE]` after 1,303 s | 19:04 | Mid-stream drop, not the 30-min mark | The client retried it, and the retry succeeded |
| **11** | **`[DONE]` with no content, no reasoning, no usage, no `finish_reason`** | **Three events, each ending several streams within the same 1–2 s: 15:48:00 (5 streams), 16:57:26 (3), 17:14:26 (3)** | Server-side events. The calls had run 3.5–16 min | Since 16:00 the client treats an empty `[DONE]` as a retryable failure. The first AI pack had started before that fix, so it recorded 8 windows as failed; they're queued to re-run |
| 1 | Stream ended without `[DONE]` after 509 s | 22:13 | Mid-stream drop (L1 rust-ecosystem) | Retried, OK |
| 3 | Stream ended without `[DONE]` after **1,800–1,801 s** | 22:42 (2), 00:03 | ~30-min cutoff on AI Ledger windows with long answers (70–140K output tokens at ~55 tok/s is close to 30 min) | Retried. The first two succeeded on their next try. ai-sel-2024:w0030 hit the cutoff twice and is on its 3rd attempt of 6 |
| 1 | `HTTP 502 "The model is temporarily unavailable"` | 23:15 | Server | Retried, OK |
| **6** | **The same empty `[DONE]`** | **Two more events: 23:33:54 (2 streams), 23:52:40 (4)** | Server-side | 5 caught by the empty-stream check and retried |
| **1** | **`[DONE]` after one line of content, with no usage and no `finish_reason`** | 23:52:40, same event | A new variant: the stream was cut after it had started answering | Our check missed it, because it only looked for *empty* streams, so one L2 subject (gpu-shortage) was saved as finished with 1 line instead of ~30. Fixed at 00:10 Dec 12: `[DONE]` without usage and `finish_reason` is now a retryable failure. No successful call in 630 ever lacked them. The bad row was set aside and re-queued |
| 4 | Stream ended without `[DONE]` after 1,800–1,802 s | Dec 12 00:22, 00:24, 01:55, 03:26 | ~30-min cutoff on long L2/AI Ledger answers | Retried, OK |
| 3 | Stream ended without `[DONE]` after 20–250 s | Dec 12 02:27, 08:06, 08:17 | Mid-stream drops | Retried, OK |
| **5** | **`[DONE]` with no usage or `finish_reason`** (3 empty, 2 after some content) | **Dec 12 07:06–07:28**, spread over 22 min, after 4.5–15 min of running | Server-side. Unlike the earlier events, these weren't within 1–2 s of each other | All 5 caught by the checks above and retried, OK |
| **6** | **Silent stall: the stream stayed open but sent nothing for 30 min, until our read timeout fired** | **Dec 12, last bytes 08:37–08:42**, on all 6 open AI Ledger calls (the other 4 slots happened to be idle) | Server-side, new. Our read timeout is 1,800 s, because a big prefill can legitimately send nothing for minutes | Retried, OK. Cost ~3 slot-hours. A shorter idle timeout would catch this sooner, but we haven't measured the longest legitimate silence, so we left it |

**Outside the deliberate probes,** across 655 production attempts by 00:10 JST Dec 12:
- **5 server events** that ended several open streams at once (18 streams in all);
- **5 cutoffs at ~30 min**;
- **2 mid-stream drops**;
- **1 HTTP 502.**

Nothing else failed. **Correction (00:10 Dec 12):** an earlier version of this page said each event hit *every* open stream. The ledger says otherwise. In every event, 5–8 other calls were open and stayed up, while 2–5 were cut. That fits one backend replica restarting more than an outage. It's a guess; we can't confirm it from outside.

**Update (18:30 JST Dec 12):** the next 1,013 attempts (00:10 → 18:20 Dec 12) had 18 failures: 4 cutoffs at ~30 min, 3 mid-stream drops, 5 cut streams with no usage, and one stall that froze 6 streams at once (rows above). Every one was retried and succeeded. No result was lost, but the stall alone used ~3 slot-hours.

## 3. Speed

**Output speed is the binding constraint, not input.** Each call generates **~50–150 output tokens/s**, counting reasoning. Median per pass (calls with >2K output):

| Pass | Calls | Latency, median / max | Output tokens/s, median (range) | Reasoning share of output |
|---|---|---|---|---|
| P1 pilot (500K windows, strict JSON) | 10 | 650 / 1,002 s | 69 (57–156) | 70% |
| AI Ledger (~150K selected text) | 77 | 395 / 1,742 s | 78 (49–153) | 86% |
| Story labels (2K title lines) | 36 | 459 / 1,345 s | 113 (53–144) | 77% |
| Judge (2.6M input) | 2 | 644 / 668 s | 58 | 58% |
| L1 / L2 / L3 (0.5–2.8M input) | 3 | 296–496 s | 14–76 | 87–93% |

**Account-wide output** with 9–10 calls in flight, per 30 minutes (JST):

| Window | Calls finished | Output tokens/min |
|---|---|---|
| 15:00 | 25 | 38.0K |
| 15:30 | 38 | 37.5K |
| 16:00 | 33 | 45.8K |

That's **~2.3–2.7M output tokens per hour** for the whole account. With 10 concurrent requests and ~50–150 tokens/s each, this is the ceiling. It decided our design (§7).

**Time to first token** varies a lot for the same input:
- A ~200K-token uncached call: **4 to 117 s** (Phase 0 ramp).
- A ~1M-token call: 98 s.
- A 3.4M-token call: 269 s.

**Window size vs throughput** (small output, effort `low`):

| Window | Calls in flight | Input tokens/min |
|---|---|---|
| 3.4M | 1 | 0.73M |
| 1M | 4 | 0.91M |
| 500K | 9 | **1.53M** |

## 4. Reasoning

- **Reasoning is 58–93% of all output tokens** (table above).
- **No control we tried reduced it.** Probe: "list 30 languages with years", effort `low`:

  | Setting | Reasoning tokens |
  |---|---|
  | `reasoning_effort: low` | 744 |
  | `reasoning_effort: minimal` (accepted) | 1,004 |
  | `extra_body.reasoning.max_tokens: 500` | 748 |
  | `extra_body.reasoning.effort: minimal` | 1,305 |
  | `extra_body.thinking.budget_tokens: 500` | 519 |
  | `extra_body.max_reasoning_tokens: 500` | 916 |

  On real 500K windows, `thinking.budget_tokens: 2000` gave 14K and 21K reasoning tokens. `low` vs `high` on 5 pilot windows: `high` was slower and not reliably better (`reports/pilot_p1.md`).
- **Reasoning streaming is intermittent.**
  - With `response_format: json_schema` it was **never** streamed (29 of 29 calls; first token = first content).
  - Without a schema it streamed in only **33 of 117** calls, and the split held through every half hour of the day.
  - When it doesn't stream, the connection sends nothing for minutes. For example, a fully cached 508K window sat 116 s before its first token, and 360–900 s is common. Combined with the ~30-min cutoff, the only reliable mitigation is keeping each call well under 30 min.
- **Truncation:** at `max_tokens` the content is empty and everything was reasoning (`finish_reason=length`). That's documented, and it means caps must leave room for reasoning.

## 5. Caching

| Layout (~100K prefix, second call 15 s later) | Cached on the second call |
|---|---|
| System + **one** user message (document + instructions) | **0** |
| Document inside the system message | **0** |
| System + **user(document)** + **user(instructions)** | 101,376 / 101,442 |
| One user message + `prompt_cache_key` | 101,632 / 101,712 |

- **Lifetime:** a hit after 15 minutes (≥30 min not measured).
- **Concurrent first calls on a new prefix get partial, unreliable hits:** 122K / 0 / 8K out of 200K. Send follow-ups after the first call has read its input.
- **In production:** the Judge's second stage reused **2,583,808 cached tokens** of its 2.6M story list.
- `prompt_cache_key` and `stream_options.include_usage` both work, though neither is in the docs.

## 6. Output quality and model behavior

- **Strict `json_schema` works:** valid JSON, exact keys, enums respected. **Free-form JSON** sometimes has type slips, such as IDs as strings or a list field written as one string, so we coerce types in code.
- **Cited IDs are accurate:** 238/240 valid in Phase 0; 0–2 bad IDs per 500K window in the P1 pilot; 0 bad IDs in the L1–L3 pilot.
- **Big combined outputs drop whole sections at random.** One call asked for labels, entities, predictions, retrospectives and complaints on a 500K window. Across 10 runs, complaints came back empty 7 times, all entities once, and all predictions once. Focused calls don't do this.
- **Verbose per-item JSON lowers coverage.** The full AI Ledger record (12 fields per provider) covered **10–23%** of candidate comments, at ~850 output tokens per record. Minimal text lines covered **88%** at ~77 tokens.
- **It refuses to fabricate.** Asked to pick 20–40 "races" from 75K raw story titles, it returned empty lists and explained it couldn't count mentions by eye without making numbers up. With a deterministic count table it produced grounded races. That's the behavior you want.
- **It limits how much it will write in one reply, and says so.** In L4 (per-person AI journeys, ~1M tokens holding 70–150 people per call), coverage varied from 24% to 86% of the people in a batch. One batch stopped partway with an explicit note: it wasn't covering the rest, wouldn't pad with guessed dates and ids, and asked for batches of 10–20. Another declined the whole batch after 83 reasoning tokens ("I can't do this one… exact counting and tracking of state changes across 69 long comment histories"). Asking for one summary line per person helped a little. Batches of at most 40 people (~300K tokens) fixed it. That's honest behavior, but it caps per-call output for many-item tasks, so we check coverage in code and retry low-coverage batches.
- **The same long prompt twice gives the same shape, not the same dates.** We re-ran 12 L3 calls (0.5–3.2M tokens) with the identical prompt. Both runs found a few long phases (median 2.67 and 2.67 years between flips), often with the same sequence of shifts, but only 23% of flips fell within three months of each other. On the biggest inputs, both runs often dated a flip to a January. Treat month-level dates from one long call as one reading.
- **Closed book, it made up an answer instead of saying UNKNOWN, once in eleven.** Asked about ten 2026 launches with no documents, and told to answer UNKNOWN unless it had specific knowledge, it said UNKNOWN to nine, often naming the nearest thing it did know (Kimi K2, DGX Spark, Gemini 3 Pro). For Jev it described a tax and accounting agent with an invented model lineup. The Jev question also asked for its training cutoff, and named both a company and a product line, which may have made a guess feel safer. In a one-line-per-name list of 200 new names it said UNKNOWN to 199. Its self-reported cutoff ("around March 2025") conflicts with it dating a Nov 2025 launch, so we don't rely on it.
- **Token count calibration:** our tiktoken `o200k_base` estimate ÷ Savant's `prompt_tokens` = **0.977–0.980**, stable over 37 calls.

## 7. What this meant for the design

- **Output is the scarce resource.** The original plan was one big tagging call per 500K window over the AI era (~2,640 windows). That would have needed ~145M output tokens, **30+ hours**. We dropped it (Gio's call, 14:40).
- **We spend Savant's output where long context matters instead.** That means one call per *subject* over its full history (L1–L3), and a Judge over the whole timeline. These take 2–3M tokens in and 4–40K out.
- **We do discovery and counting deterministically.** DuckDB keyword passes over 50M items take minutes, not hours.
- **Bulk tagging uses the leanest format that works:** plain text lines, not JSON.

## 8. Problems outside SubQ

| What | Detail |
|---|---|
| Hugging Face dataset is stale | `open-index/hacker-news` stopped on 2026-08-22, missing Aug 22 → today |
| ClickHouse public playground | `demo` user: 10K rows per query (HTTP 500 above that) and **60K rows per hour** quota. A backfill would take ~26 h, so we abandoned it |
| Official HN Firebase API | One item per request, **~45–55 items/s regardless of concurrency** (HTTP/1.1 at 64 and 256 connections, HTTP/2 at 256 and 512 streams). Range queries (`orderBy="$key"`) return 401. Backfilling 1.45M items took ~8 h |
| macOS clamshell sleep | With the lid closed on battery, the Mac slept 00:03–07:30 despite `caffeinate -dimsu`. Nothing ran overnight. Fix: AC power with the lid open |
| Our VPN switched relays (Dec 12, 20:14–20:19) | Mullvad reconnected, then moved to a different exit relay. All 7 calls in flight were through the old exit, so they stayed "established" locally but never got another byte. Our client would only have noticed at its 30-min read timeout. We saw it in the byte counters (7 connections silent for 7+ min), confirmed it in Mullvad's log, and restarted the two jobs. They resumed from their saved windows; we lost ~15 min of 7 calls' work. **The same log shows the tunnel up without a break from Dec 11 07:30 until this event**, so the server-side events in §2, including the 08:40 stall, weren't caused by our network |

## 9. Our own mistakes (fixed)

| Mistake | Effect | Fix |
|---|---|---|
| The spec put document + instructions in one message | 0 cache hits | Split layout + `prompt_cache_key` (§5) |
| The Phase 1 estimate assumed fast output ("P1 ≈ 9–11 h") | Off by 3×. Real: 30+ h | The pilot measured it before any full pass ran; plan changed |
| The P1 prompt asked for five things in one call | Sections dropped at random | Focused calls |
| The Judge's aliases were used raw | "do" counted DigitalOcean in **6.3M** items, "https" TLS in 4.0M | A documented alias sanitizer |
| Queue scripts waited on `pgrep -f "<pattern>"` | Each script matched its own command line and would have waited forever | Waiters on process IDs |
| L1 parser expected bare IDs | The model wrote `#C 712549`, so 80 lines parsed to 0 | Accept the prefix; re-parse saved outputs with no new call |
| Empty months wrote null-typed Parquet columns | DuckDB couldn't combine the files | Explicit schemas |
| A month with no stories (2006-11) | Thread rendering crashed | Treat it as empty |
| We first wrote "reasoning streams if you drop the JSON schema" | Not true: it streams in only ~28% of calls without a schema (§4) | Corrected here and in the docs |
| The ablation called `enc(text)` instead of `enc().encode_ordinary(text)` | Every arm crashed before its first API call, and it went unnoticed for 7 h | Fixed; smoke-test the full call path before a long run |
| The ablation scorer globbed `b*.json` for batch outputs | It also matched its own `batches.json`, so a finished RAG arm read as unfinished on a re-score | Glob `b[0-9]*.json`. Caught before any wrong number was published |
| We set the L4 run's in-flight cap to 16M tokens, ignoring the documented 5M limit (§1) | About half the L4 batches were refused with 429 and had to be rerun | Back to a 4.5M cap; the limiter's default exists for this reason |
| Next jobs weren't chained to start automatically | 4 slots idle 08:10–11:02 and again 17:29–18:22 Dec 12 (about 4 h) | Queue the follow-on job before the current one ends |

---

## Asks for SubQ, if useful

1. A reasoning budget that's respected (`thinking.budget_tokens` or similar). Bulk tagging would get several times faster.
2. Stream reasoning (or keep-alives) in every mode, and document the ~30-min request limit.
3. Treat an end-of-stream with no content or usage as an error event, so clients don't record empty successes. We saw three such events in one afternoon.
4. Document the cache layout (document in its own message, plus `prompt_cache_key`). It's the difference between 0% and ~100% hits.
5. Higher concurrency for long jobs. With output at ~50–150 tokens/s per call, concurrency is the only throughput lever.
6. A heartbeat (an SSE comment every ~30 s) while a request is prefilling or reasoning. Then a client could tell a slow call from a stalled one in a minute instead of 30 (see the Dec 12 stall in §2).

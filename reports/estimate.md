# Estimate: AI-era pass (Phase 1)

Written Fri Dec 11 ~09:20 JST from real pack totals and measured throughput.
Inputs: `reports/pack_stats.md` (pack `ai-500k`), `reports/api_probe.md`, and `runs/probe/windows_*.json`.

## Scope

Gio decided on Dec 11 to **start small**: the **AI era, 2022-11 → today (2026-12-11)**.

| | Windows | Stories | Comments | ≈ Savant tokens |
|---|---|---|---|---|
| Packed: 2022-11 → 2026-08-21 | 2,436 | 1.23M | 13.4M | **1.218B** |
| HN API backfill: Aug 22 → Dec 11 (estimated) | ~200 | ~0.1M | ~1.0M | ~0.10B |
| **AI era total** | **~2,640** | **~1.33M** | **~14.4M** | **~1.32B** |

Our tiktoken estimate ÷ Savant's count = **0.980** on 14 real windows (0.978–0.981), well within the 5% tolerance, so no re-pack.

## Window size: 500K, with 9 calls in flight

Measured on 2023-03 windows, sent at the start of a fresh rate-limit minute, effort `low`, small JSON output:

| Window | Calls in flight | Batch wall time | Input tokens/min (batch) | Per-call latency |
|---|---|---|---|---|
| 3.4M | 1 | 283 s (first token at 269 s) | 0.73M | 283 s |
| 1M | 4 | 262 s | 0.91M | 84–261 s |
| **500K** | **9** | **174 s** | **1.53M** | **45–174 s (mean 96 s)** |

- Calls spend most of their time **waiting on SubQ's side**, not in our input size. So the only lever is keeping more calls in flight.
- There are two hard limits: 10 concurrent requests and 5M input tokens in flight. **500K windows hit both limits at about the same point.** Going smaller doesn't help: ~200K-token calls still took 4–117 s in Phase 0.
- **The runner must be pipelined.** It should start a new call as soon as any call finishes, rather than waiting for a whole batch, and back off on 429s.
- In flight: **9 × ~0.51M ≈ 4.6M** tokens, which leaves headroom under 5M.
- **Nothing else may use the key during a full pass.** Probes or the AI Ledger would take slots from the same organization limit.

**Expected throughput:** 9 × 0.5M every ~110–140 s. That's the measured mean of 96 s, plus 15–45 s to generate P1's larger output of ~15–25K tokens at 500–1,500 tok/s. Result: **about 2.0–2.5M tokens/min**.

## Time and cost

| Pass | Input | Output | Wall time | List price | Opus 5.5 equivalent |
|---|---|---|---|---|---|
| **P1 Discover, AI era** | 1.32B | ~50–65M (≈20–25K per window, reasoning included) | **~9–11 h** (range 8–14 h) | ~$160 | ~$6,500 |
| **AI Ledger, selected text** | ~0.25–0.45B (AI-titled threads + AI-mentioning comments with their parent and story title) | ~40–70M (~720K comments × ~50–80 tokens + reasoning) | **~3–5 h** (the 500K output tokens/min limit may bind) | ~$45–80 | ~$2,000–3,200 |
| L1–L4 + ablations (LONG_CONTEXT §9) | ~1B | small | ~6–8 h | ~$100 | can't fit (>1M context) |
| *Optional:* P1 on the rest of the archive (2006-10 → 2022-10) | ~3.2B | ~130M | ~22–28 h | ~$385 | ~$15,400 |

- The prices assume the free period is over. **During the free period, Savant costs $0.**
- **Opus-equivalent** prices the same tokens at $4/M input and $20/M output. Opus couldn't actually do it: its context is 1M, and its max output is 128K.

**Why AI Ledger reads selected text.** The plan called for re-sending each whole window 2–3 times from cache. That would count about 2.6–4B tokens against the per-minute limit (cached tokens count too), adding 18–30 h. A keyword pre-scan shows 3–9% of AI-era comments mention an AI tool. But "whole threads with any AI mention" still covers 43–75% of the text, because big threads almost always contain one LLM aside. So the selection is AI-titled threads, plus AI-mentioning comments with their parent and story title.

## Timeline (JST)

| When | What |
|---|---|
| Fri ~15:15 | HN API backfill done. Pack Aug 22 → Dec 11 (~10 min) |
| Fri, by ~15:00 | P1 pilot (one window per year, plus a week of 2023-03) and AI Ledger pilot. **CHECKPOINT** |
| Fri ~16:00 → Sat ~03:00 | **Full P1, AI era** (~10 h) |
| Sat ~03:00 → ~08:00 | AI Ledger, selected text (~4 h) |
| Sat | Judge, then L1–L4 and ablations (~8 h of calls) |
| Sat night → Sun | Optional: P1 on 2006–2022 (~24 h). **Only if a limit increase comes through** or everything above is done early |
| **Sun 23:59** | Target: all Savant-heavy work done. The free period ends at an unconfirmed time, assumed Mon 16:59 |

## Risks

- **Latency under contest load.** Calls in the same batch ranged from 45 s to 261 s. If the service slows down, every estimate above scales with it. `hns status` will show live tokens/min.
- **Output-heavy windows.** In 2025–26, many story labels plus the AI-related tags could push P1 output past 25K tokens per window. Set `max_tokens` around 120K, since reasoning counts toward it.
- **Mac sleep.** Keep the Mac on AC power with the lid open (`reports/api_probe.md`).
- **A limit increase from SubQ** would shorten everything above roughly in proportion. Still worth asking.

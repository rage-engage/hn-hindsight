# Pilot: P1, AI Ledger and story labels (Fri Dec 11, 13:40–14:30 JST)

## Headline

**Savant's output speed, not its input, is the bottleneck.**
- Each call generates about **55–180 tokens/s** (typically ~120–150), counting its hidden reasoning.
- With 10 calls allowed at once, the account can generate about **3.5–5M output tokens per hour**. That's ~150–250M tokens from now to Sunday night, if nothing ever sits idle.
- The original P1 design needs ~55K output tokens per window, so the AI era alone (2,640 windows) would need ~145M tokens and **~30+ hours**.

Reasoning is the bulk of every output, typically 60–90%. **No control we tried reduces it:**
- `reasoning_effort` `low`, and also `minimal` (which is accepted but does nothing)
- `reasoning.max_tokens`
- `thinking.budget_tokens`

Also, when the response uses a JSON schema, reasoning isn't streamed. So time to first token includes all the reasoning: 116 s even on a fully cached 508K window.

## P1, one call per 500K window (schema `p1.v1`)

| Window | Effort | Time | Output (reasoning) | Entities | Predictions | Retrospectives | Complaints | Labels |
|---|---|---|---|---|---|---|---|---|
| w0100 (2022-12) | low | 657 s | 40K (32K) | 62 | 13 | 15 | 68 | 100% |
| w0450 (2023-06) | low | 889 s | 60K (37K) | 94 | 9 | 10 | 0 | 100% |
| w1100 (2024-06) | low | 435 s | 55K (40K) | 71 | 10 | 6 | 0 | 100% |
| w1500 (2025-02) | low | 527 s | 35K (19K) | 47 | 6 | 8 | 0 | 100% |
| w2300 (2026-06) | low | 466 s | 67K (47K) | 120 | 18 | 16 | 39 | 100% |
| w0100 | high | 969 s | 60K (50K) | 209 | **0** | **0** | 0 | 100% |
| w0450 | high | 1,015 s | 72K (42K) | 142 | 4 | 10 | 34 | 100% |
| w1100 | high | 505 s | 78K (56K) | 178 | 20 | 15 | 0 | 100% |
| w1500 | high | 711 s | 41K (31K) | **0** | 10 | 5 | 0 | 100% |
| w2300 | high | 656 s | 82K (59K) | 82 | 17 | 25 | 0 | 100% |

- The output is valid: 0–2 bad IDs per window, and story labels reached 100% after a small gap-fill call.
- But **sections come back empty at random** in this combined call: complaints in 7 of 10 runs, and entities or predictions in some.
- `high` is not reliably better than `low`, and it's slower.

**Split test on w1100, at `low`:**

| Call | Output (reasoning) | Time |
|---|---|---|
| Without labels | 35K (28K) | 270 s |
| Labels only | 23K (15K) | 185 s |

Splitting makes each section more reliable, but the total output stays the same.

The golden eval for the new tags (synthetic window) passes **15/15** at `low`.

## Story labels from title lines

- **Input:** 2,000 stories from 2024-06 with ≥3 comments, one `id | domain | title` line each (43K tokens).
- **Result:** 1,994 labeled.
- **Cost:** 58K output (46K reasoning), so **~29 output tokens per story**. Took 1,009 s.

## AI Ledger on selected text (`ai-sel-pilot`, ~145K-token windows)

| Format | Window | Time | Output (reasoning) | Records | Keyword candidates covered | Output per record |
|---|---|---|---|---|---|---|
| Full JSON schema (AI_PULSE §4) | w0005 | 358 s | 54K (36K) | 211 | 23% | ~260 |
| Full JSON schema | w0060 | 559 s | 82K (74K) | 97 | **10%** of 612 | ~850 |
| **Minimal text lines** | w0060 | 451 s | 55K (47K) | **711** | **88%** of 612 | **~77** |

**Minimal line format:**

`<cid> <provider>:<rel>:<sent> … [sw:<from>><to>:<status>] [lock:<reason>] [why:<aspect>±,…]`

It keeps what AI Pulse charts need: provider, relation, sentiment, switches, lock-in and reasons. It drops surface, model, use, who, ctx and conf.

**Selection size:** ~2M tokens a month, so the AI era is ≈ 0.1B input tokens. Its output: ≈ 450K records × 77 ≈ **35M output tokens**.

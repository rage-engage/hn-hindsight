# L4: AI switching journeys — talk vs. walk

Generated 2026-12-13 02:19 UTC by `hns l4 report` (no model call).

**What ran.** 2,073 of the 2,289 commenters with a switch-related AI Ledger tag got a per-person journey. Each person's whole Nov 2022 → Dec 2026 AI history is in one context, under a pseudonym (`@u_` plus 8 hex of a salted hash), in batches of at most 40 people. Savant tracked a state machine per provider (using, trialing, considering leaving, left, returned, multi-homing, locked in), citing comment ids. Mean coverage was 93% of the people in each batch (lowest 70%). Per-person journeys stay in `data/l4/`, and only totals with at least 20 people are published.

## Talk vs. walk

| | People |
|---|---:|
| Considered leaving a provider (person–provider pairs) | 1,051 |
| …and later said they left it | 164 (16%) |
| …left within 180 days | 124 |
| …and later came back | 24 |

Median time from first considering it to leaving: **60 days**.

## By the provider they considered leaving

| Provider | Considered leaving | Left | Median days |
|---|---:|---:|---:|
| Anthropic | 541 | 17% | 56 |
| OpenAI | 260 | 14% | 129 |
| Google | 103 | – | – |
| Microsoft | 72 | – | – |
| Other | 35 | – | – |

## By the year they first considered it

| Year | Considered leaving | Left |
|---|---:|---:|
| 2023 | 73 | – |
| 2024 | 82 | – |
| 2025 | 224 | 20% |
| 2026 | 664 | 14% |

## Where leavers went

| From | To | People |
|---|---|---:|
| Anthropic | OpenAI | 214 |
| OpenAI | Anthropic | 113 |
| OpenAI | Google | 52 |
| Anthropic | Other | 52 |
| Anthropic | Google | 36 |
| Google | OpenAI | 33 |
| Microsoft | Other | 29 |
| Other | Anthropic | 28 |
| Anthropic | Local / open weights | 25 |
| Google | Anthropic | 24 |
| Anthropic | DeepSeek | 24 |
| Microsoft | Anthropic | 22 |
| OpenAI | Local / open weights | 21 |
| OpenAI | Other | 20 |

## Caveats

- The cohort was selected through AI Ledger switch tags, so it over-represents people who talk about switching. These rates describe that group, not HN commenters in general.
- "Left" means the person said so in a later comment. People who left and stopped posting about it count as not having left.
- This is per-person tracking. Each batch is ~300K tokens, beyond a 128K model's window, but a pipeline could process one person at a time, so we don't count L4 as evidence that long context is necessary.
- Parse: 10,110 state-change lines; 159 used a state or provider outside the vocabulary and were dropped; 4 cited ids not in the context.

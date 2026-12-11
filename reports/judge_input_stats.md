# Judge input: story-list size by score threshold

One line per live story: `date | points | comments | domain | title` (`docs/LONG_CONTEXT.md` §6).
Estimated tokens use tiktoken o200k; ≈ Savant multiplies by 1.024. The Judge's budget is about 2.5–3M tokens for this list.
Data through 2026-08-21.

| Score ≥ | Stories (all years) | ≈ Savant tokens (all) | Stories (≥ 2022-11) | ≈ Savant tokens (≥ 2022-11) |
|---|---|---|---|---|
| 50 | 306,191 | 9.13M | 50,859 | 1.54M |
| 100 | 175,988 | 5.22M | 29,980 | 0.90M |
| 200 | 75,612 | 2.24M | 14,061 | 0.42M |
| 300 | 38,300 | 1.13M | 7,627 | 0.23M |
| 500 | 13,098 | 0.38M | 2,934 | 0.09M |

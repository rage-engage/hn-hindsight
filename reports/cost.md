# What it cost

Generated 2026-12-14 23:29 UTC by `hns cost` from `runs/ledger.jsonl`, which logs every Savant call. List prices are $0.10/M input, $0.01/M cached input and $0.50/M output. The Opus-equivalent column prices the same tokens at Opus 5.5 rates ($4/M input, $0.20/M cache read, $20/M output), for comparison only, since Opus can't take most of these inputs. All of it ran during SubQ's free API period (Dec 10–13, 2026), except the three `pelican` calls (Dec 14, $0.04).

"Calls" counts attempts, including retried failures; "Errors" are the attempts that failed and were retried (server cut-offs, stalls, 429s; see SAVANT_FIELD_NOTES.md §2).

| Pass | Calls | Errors | Input | Cached | Output | Reasoning | List $ | Opus-equiv $ |
|---|---|---|---|---|---|---|---|---|
| ablation | 666 | 13 | 78.6M | 6.1M | 4.30M | 3.97M | $9.46 | $377 |
| ai | 1,653 | 46 | 148.1M | 1.0M | 68.88M | 59.69M | $49.16 | $1,966 |
| aipulse | 8 | 0 | 0.1M | 0.0M | 0.08M | 0.07M | $0.06 | $2 |
| eval | 2 | 0 | 0.0M | 0.0M | 0.00M | 0.00M | $0.00 | $0 |
| exp | 6 | 0 | 2.2M | 1.0M | 0.22M | 0.17M | $0.24 | $9 |
| judge | 6 | 1 | 13.2M | 5.3M | 0.15M | 0.09M | $0.92 | $36 |
| l1 | 30 | 1 | 35.1M | 0.0M | 0.95M | 0.91M | $3.98 | $159 |
| l2 | 51 | 5 | 63.5M | 0.0M | 1.14M | 1.07M | $6.92 | $277 |
| l3 | 40 | 1 | 51.0M | 0.0M | 0.27M | 0.24M | $5.23 | $209 |
| l4 | 69 | 38 | 25.5M | 4.4M | 2.98M | 2.57M | $3.65 | $145 |
| labels | 271 | 0 | 11.1M | 0.2M | 14.73M | 11.55M | $8.46 | $339 |
| newtech | 25 | 6 | 3.4M | 0.0M | 0.11M | 0.09M | $0.39 | $16 |
| p1 | 19 | 0 | 5.0M | 0.0M | 0.59M | 0.41M | $0.80 | $32 |
| pelican | 3 | 0 | 0.3M | 0.2M | 0.04M | 0.03M | $0.04 | $1 |
| probe | 109 | 12 | 33.1M | 11.8M | 0.15M | 0.14M | $2.32 | $90 |
| **all** | 2,958 | 123 | 470.3M | 29.9M | 94.60M | 80.99M | $91.64 | $3,660 |

Pass names: `ai` is the AI Ledger (per-comment AI tags); `labels` is story topic labels; `judge` is the 2.65M-token whole-history read; `l1`–`l4` are the long-context tasks; `ablation` is the comparison arms (chunked, RAG, the 100K reads of whole histories) and the L3 reruns; `newtech` is the ten launch deep dives, the discovery pass and the closed-book control; `probe`, `p1` and `exp` are API measurements and early pilots. `pelican` is a small bonus on the site, not a long-context task.

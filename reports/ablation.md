# Ablation: does L1 need long context?

Generated 2026-12-12 10:19 UTC by `hns ablation report` (no model call). Run `v1_ge200_run1`.

The same L1 task (find the predictions in a subject's history, judge each against what HN said later, and cite the later comments) ran three ways on the same subjects, with the same model, effort and output format:

- **A. Chunked:** the subject's dossier split by time into ~100K-token slices, one call per slice, then a merge call over the slices' output lines (map-reduce).
- **B. Vector RAG:** each prediction that the full-context run found is embedded (bge-small-en-v1.5, local), and its most similar *later* comments from the same dossier are retrieved, ~16K tokens per prediction. Savant judges it from those alone. This arm is generous: it's handed the predictions and doesn't have to find them.
- **D. Chunked finds, RAG judges:** the predictions arm A found (its merged list), each judged the same way as B, from its ~16K tokens of most similar later comments. This is the strongest short-context pipeline we built: nothing in it is handed over from the full-context run.
- **E. Same as D, but the judge may reject:** D's prompt (like B's) has no verdict for "this isn't a forecast", so it judged everything A surfaced. E adds `not_prediction`. Everything else is identical to D.
- **C. Full context:** the whole dossier in one call (the main run).

Every arm goes through the same rules: evidence must exist and be at least 90 days after the prediction. Politics is filtered out.

## Per subject

| Subject | Arm | Calls | Input tok | Judged | Median gap (y) | Judged ≥5 y | Of C's judged | Same direction as C | C's ≥5 y calls kept | Only in this arm | Audited gold kept |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| vcs-migrations | C | 1 | 1.10M | 48 | 9.3 | 38 | – | – | – | – | – |
| vcs-migrations | A | 12 | 1.11M | 79 | 0.8 | 3 | 22 of 48 | 20 | 19 of 38 | 57 | 2 of 7 |
| vcs-migrations | B | 10 | 0.89M | 44 | 9.0 | 37 | 44 of 48 | 37 | 35 of 38 | 0 | 3 of 7 |
| vcs-migrations | D | 33 | 2.97M | 129 | 5.2 | 67 | 26 of 48 | 20 | 24 of 38 | 103 | 3 of 7 |
| vcs-migrations | E | 33 | 2.97M | 101 | 6.3 | 60 | 23 of 48 | 16 | 19 of 38 | 78 | 2 of 7 |
| cloud-hosting-costs | C | 1 | 0.92M | 20 | 9.0 | 11 | – | – | – | – | – |
| cloud-hosting-costs | A | 11 | 0.93M | 73 | 0.9 | 1 | 7 of 20 | 6 | 5 of 11 | 66 | 0 of 0 |
| cloud-hosting-costs | B | 5 | 0.39M | 21 | 11.4 | 13 | 20 of 20 | 18 | 11 of 11 | 1 | 0 of 0 |
| cloud-hosting-costs | D | 31 | 2.73M | 120 | 3.6 | 42 | 10 of 20 | 7 | 5 of 11 | 110 | 0 of 0 |
| cloud-hosting-costs | E | 31 | 2.73M | 106 | 3.5 | 37 | 9 of 20 | 8 | 5 of 11 | 97 | 0 of 0 |
| sqlite-everywhere | C | 1 | 0.56M | 39 | 4.5 | 19 | – | – | – | – | – |
| sqlite-everywhere | A | 7 | 0.57M | 58 | 0.8 | 3 | 12 of 39 | 8 | 5 of 19 | 46 | 0 of 3 |
| sqlite-everywhere | B | 10 | 0.87M | 39 | 4.7 | 18 | 36 of 39 | 28 | 19 of 19 | 3 | 3 of 3 |
| sqlite-everywhere | D | 22 | 2.02M | 92 | 4.1 | 34 | 21 of 39 | 14 | 10 of 19 | 71 | 2 of 3 |
| sqlite-everywhere | E | 22 | 2.02M | 64 | 4.0 | 22 | 21 of 39 | 17 | 9 of 19 | 43 | 2 of 3 |
| open-weight-models | C | 1 | 0.62M | 44 | 1.7 | 0 | – | – | – | – | – |
| open-weight-models | A | 8 | 0.63M | 70 | 0.5 | 0 | 11 of 44 | 8 | 0 of 0 | 59 | 0 of 2 |
| open-weight-models | B | 12 | 1.05M | 45 | 1.7 | 0 | 38 of 44 | 25 | 0 of 0 | 7 | 0 of 2 |
| open-weight-models | D | 43 | 3.84M | 160 | 1.3 | 0 | 28 of 44 | 18 | 0 of 0 | 132 | 1 of 2 |
| open-weight-models | E | 43 | 3.84M | 142 | 1.4 | 0 | 25 of 44 | 14 | 0 of 0 | 117 | 0 of 2 |

## Totals

| Arm | Judged | Judged with evidence ≥5 years later | C's ≥5-year calls this arm also settled | Audited-supported calls this arm also got right |
|---|---:|---:|---:|---:|
| C. Full context | 151 | 68 | – | – |
| A. Chunked | 280 | 7 | 29 of 68 | 2 of 12 |
| B. Vector RAG (handed C's predictions) | 149 | 68 | 65 of 68 | 6 of 12 |
| D. Chunked finds, RAG judges | 501 | 143 | 39 of 68 | 6 of 12 |
| E. Chunked finds, RAG judges, may reject | 413 | 119 | 33 of 68 | 4 of 12 |

## Verdict mix

Share of each arm's judged verdicts, and, on the predictions both C and the arm judged, how often the arm agreed with C's `came_true` and `came_false`.

| Arm | came_true | partly | came_false | Rejected as not a forecast | Agrees with C's came_true | Agrees with C's came_false |
|---|---:|---:|---:|---:|---:|---:|
| C. Full context | 23% | 62% | 16% | – | – | – |
| A. Chunked | 22% | 66% | 12% | – | 11 of 15 | 7 of 11 |
| B. Vector RAG | 21% | 70% | 9% | – | 24 of 32 | 9 of 21 |
| D. Chunked + RAG | 18% | 77% | 5% | – | 13 of 21 | 5 of 16 |
| E. Chunked + RAG, may reject | 17% | 77% | 6% | 91 | 12 of 20 | 7 of 14 |

## What chunking missed

For each subject, this is C's longest-range settled prediction (comment evidence, not titles) that the chunked arm didn't settle.

| Subject | Prediction | Claim (Savant's paraphrase) | Full context | Chunked | RAG | Chunked+RAG (D) | D, may reject (E) | Settled by |
|---|---|---|---|---|---|---|---|---|
| vcs-migrations | 2009-04, [574574](https://news.ycombinator.com/item?id=574574) | Git is text-optimized and will stay poor at large binary files. | came_true (15 y later) | not found | came_true | not found | not found | [21979918](https://news.ycombinator.com/item?id=21979918), [39093245](https://news.ycombinator.com/item?id=39093245) |
| cloud-hosting-costs | 2007-11, [78116](https://news.ycombinator.com/item?id=78116) | Heroku will be huge for little apps, little help for bigger ones | partly (13 y later) | not found | partly | not found | not found | [20064519](https://news.ycombinator.com/item?id=20064519), [26786444](https://news.ycombinator.com/item?id=26786444) |
| sqlite-everywhere | 2011-02, [2174337](https://news.ycombinator.com/item?id=2174337) | Using SQLite as the only data store is a bad idea. | partly (14 y later) | not found | partly | not found | not found | [25169149](https://news.ycombinator.com/item?id=25169149), [42162423](https://news.ycombinator.com/item?id=42162423) |

## Caveats

- Four subjects; this is a pilot-sized comparison, not a benchmark.
- C is the reference for "same direction", and C isn't always right: the hand audit found 26 of 40 C verdicts fully supported. The audited-gold column uses only those.
- B is given C's predictions, so B's "judged" can't exceed C's set. What it measures is whether retrieval finds the evidence.
- D can only settle predictions that A's slices surfaced; "C's ≥5-year calls kept" for D is capped by A's recall of C's predictions.

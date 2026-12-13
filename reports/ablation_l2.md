# Ablation: does L2 ("what was never fixed?") need long context?

Generated 2026-12-13 02:19 UTC by `hns ablation l2-report` (no model call). Run `v1_ge200_run1`.

The same L2 task (merge a subject's complaints and requests into canonical issues, with first seen, last seen and status) ran three ways:

- **A2. Chunked:** ~100K-token time slices with the same instructions, then a merge call over the slices' issue lines.
- **B2. Vector RAG, handed C's issues:** for each issue, its ~16K tokens of most similar comments from *any* year (local bge-small-en-v1.5), from which Savant re-derives first seen, last seen and status. Generous: it gets the issue list for free.
- **C. Full context:** the whole dossier in one call (the main run).

There's no ground truth for L2, so arms are compared with C. A2's issues are matched to C's by embedding similarity (cosine ≥ 0.8, one-to-one); B2 keeps C's slugs. "Evidence span" is the time between the earliest and latest comment an issue cites, which can be checked; "claimed span" is what the model wrote.

| Subject | Arm | Issues | still_open / recurring / faded / fixed | Claimed span (median y) | Evidence span (median y) | Open issues with ≥10 y of evidence | Matched to C | Same status as C | First seen within 1 y of C | C's long open issues kept as open |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| cloud-hosting-costs | C | 31 | 13 / 12 / 6 / 0 | 4.5 | 5.1 | 5 | – | – | – | – |
| cloud-hosting-costs | A | 40 | 21 / 3 / 16 / 0 | 5.4 | 5.2 | 8 | 19 of 31 | 9 | 8 | 3 of 5 |
| cloud-hosting-costs | B | 31 | 22 / 0 / 9 / 0 | 8.7 | 8.7 | 12 | 31 of 31 | 17 | 21 | 5 of 5 |
| vcs-migrations | C | 27 | 24 / 0 / 3 / 0 | 13.8 | 13.8 | 16 | – | – | – | – |
| vcs-migrations | A | 37 | 22 / 0 / 15 / 0 | 9.7 | 9.7 | 13 | 20 of 27 | 16 | 8 | 8 of 16 |
| vcs-migrations | B | 26 | 23 / 0 / 2 / 1 | 14.0 | 14.0 | 18 | 26 of 27 | 25 | 10 | 15 of 16 |
| web-servers | C | 28 | 4 / 8 / 15 / 1 | 6.3 | 6.3 | 4 | – | – | – | – |
| web-servers | A | 29 | 11 / 11 / 7 / 0 | 9.2 | 9.2 | 13 | 12 of 28 | 3 | 4 | 2 of 4 |
| web-servers | B | 28 | 9 / 12 / 5 / 2 | 9.1 | 9.1 | 12 | 28 of 28 | 15 | 15 | 4 of 4 |
| single-board-computers | C | 21 | 13 / 1 / 7 / 0 | 10.2 | 10.2 | 8 | – | – | – | – |
| single-board-computers | A | 33 | 14 / 2 / 17 / 0 | 3.4 | 3.4 | 11 | 13 of 21 | 11 | 6 | 6 of 8 |
| single-board-computers | B | 21 | 14 / 5 / 2 / 0 | 11.0 | 11.0 | 14 | 21 of 21 | 14 | 13 | 8 of 8 |

Status disagreements with C are listed in `runs/ablation/<run>/L2/disagreements.json` for the hand check.


# Ablation: does L3 ("when did HN change its mind?") need long context?

Generated 2026-12-13 13:05 UTC by `hns ablation l3-report` (no model call). Run `v1_ge200_run1`.

The same L3 task (the phases of HN's consensus about a subject, and the flips between them) ran two ways:

- **A3. Chunked:** ~100K-token time slices with the same instructions, then a merge call over the slices' PHASE and FLIP lines.
- **C. Full context:** the whole dossier, every quarter's top threads from 2006 to 2026, in one call (the main run).

**Update (Dec 13): see [ablation_l3_stress.md](ablation_l3_stress.md).** It adds 6 bigger subjects, a rerun of full context, and two 100K reads of the whole history (a random sample and a search-picked one). Those 100K reads did as well as full context, so the conclusion below is about time-chunking, not context length. A flip counts as matched when A3 has a flip in the same direction (toward more positive or more negative) within 1 year of C's.

| Subject | C phases | C flips | A3 phases | A3 flips | C's flips A3 also found | A3 flips C didn't have |
|---|---:|---:|---:|---:|---:|---:|
| ai-coding-assistants | 5 | 4 | 28 | 25 | 4 of 4 | 21 |
| cloud-hosting-costs | 7 | 6 | 43 | 38 | 6 of 6 | 32 |
| css-frameworks | 7 | 5 | 26 | 25 | 4 of 5 | 21 |
| privacy-messengers | 8 | 6 | 22 | 21 | 6 of 6 | 15 |
| vcs-migrations | 6 | 5 | 32 | 31 | 4 of 5 | 27 |
| web-servers | 7 | 6 | 36 | 35 | 6 of 6 | 29 |
| **All** | | 32 | | 175 | **30 of 32** | 145 |

Unmatched flips on both sides are in `runs/ablation/<run>/L3/disagreements.json` for the hand check.

## Is that recall real, and do the flips last?

A3 reports far more flips than C, so some matches could be luck. We shifted A3's flips by a random offset (±4 years, 200 draws) to get a chance baseline.

| Window | C's flips matched by A3 | By chance (median of 200 shuffles) |
|---|---:|---:|
| ±1 year | 30 of 32 | 26 |
| ±3 months | 26 of 32 | 12 |

So chunking does find the moments full context marks. But how long does each flip's new stance hold before the next flip?

| Arm | Flips | Median years until the next flip | Reversed within 6 months |
|---|---:|---:|---:|
| C. Full context | 32 | 2.62 | 0% |
| A3. Chunked | 175 | 0.33 | 59% |

Most chunked flips are short swings. The obvious fix for a pipeline is to keep only flips whose new stance held a year or more. That leaves 29 flips, and only **5 of C's 32** are among them (±3 months). A filter can't recover the 20-year shape, because which shifts lasted is only visible across the whole history. One read of the whole history provides that; the stress test shows a 100K sample of it does too.

Caveat: C isn't ground truth. Its phases are coarse by design, and a reader could prefer the finer-grained view. What chunking can't produce is the coarse view itself.


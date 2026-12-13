# L3 stress test: what does "when did HN change its mind?" actually need?

Generated 2026-12-13 13:02 UTC by `hns ablation l3-stress-report` (no model call). Run `v1_ge200_run1`.

[ablation_l3.md](ablation_l3.md) found that time-chunking can't tell a lasting change of HN's mind from a swing. That result had three weak spots: only 6 subjects, all under 1.2M tokens; no check of whether a 100K-token model reading a thinned copy of all 20 years would do as well; and no rerun of the long read itself, so no idea how much of it is noise. This report covers all three.

Every arm gets the same L3 instructions (the phases of HN's consensus, and the flips between them), the same model and effort, and the same parser.

- **Full context, run again:** the identical prompt a second time. This is the ceiling for agreement: no arm can be expected to agree with the main run more than the main run agrees with itself.
- **Chunked:** ~100K-token time slices with the same instructions, then a merge call over their PHASE and FLIP lines.
- **Random sample:** every quarter's comments thinned at random to fit ~100K tokens in total (1 in 6 for the smallest subject, 1 in 33 for the largest), one call. The context says it's a sample. A second sample with another seed measures how much the sample matters.
- **Search-picked:** the same ~100K budget per quarter, filled with the comments most similar (local `bge-small`, first 300 characters of each comment) to the subject and to opinions about it. One call.

Measures: **held** is the median years until the next flip; **reversed** is the share of flips undone within 6 months; **January** is the share of flips dated to a January (8% if dates were spread evenly: a high share means year-rounded guesses). **Agreement** is two-way: flips in the same direction within 3 months (or a year) of the main run's, as a share of both runs' flips, so an arm that reports many extra flips is penalized. Chance shifts one run's dates by a random ±4 years (200 draws).

## Result

- **Time-chunking is what breaks this task.** Chunked reading reports 359 flips on 12 subjects; 58% are undone within six months. In a hand check, most of its short-lived flips were one or two threads' tone (below).
- **A 100K read of all 20 years doesn't break it.** A random sample keeps the shape (flips hold a median of 2.0 years, 2% undone within six months), and so does a search-picked one (3.0 years, 2%). Each agrees with the main long read about as well as the long read agrees with its own rerun: within three months, 23% (random) and 23% (search-picked) against 23% (rerun); within a year, 42% and 51% against 43%.
- **Full context's exact flip dates don't repeat.** Its rerun keeps the shape (median hold 2.67 years) and often the same sequence of shifts, but matches only 23% of flips within three months and 43% within a year. On the bigger subjects both runs often round a flip to a January.
- **One soft spot for the 100K reads:** on the six biggest subjects (1 in 17 to 1 in 33 comments kept), the search-picked read's agreement within three months fell to chance (8%, chance 8%), though within a year it held (49%). The random samples didn't drop (19% and 18%; the rerun: 15%).
- **So L3 needs the whole timeline in one view, not long context.** At up to 3.2M tokens of input, a 100K view of the same 20 years did as well on every measure we have. One reason: the L3 input is already a sample (the three most-discussed threads of each quarter), and the task asks for a coarse shape.

## All 12 subjects

| Arm | Context per call | Subjects | Flips | Held (years) | Reversed within 6 months | Dated January | Agreement ±3 months (chance) | Agreement ±1 year (chance) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Full context, one call (the main run) | 0.5–3.2M | 12 | 57 | 2.67 | 0% | 16% | – | – |
| Full context, run again | 0.5–3.2M | 12 | 58 | 2.67 | 2% | 41% | 23% (7%) | 43% (30%) |
| Chunked: time slices + a merge call | ~100K each | 12 | 359 | 0.33 | 58% | 8% | 18% (10%) | 25% (22%) |
| All 20 years, random sample | ~100K | 12 | 56 | 2.0 | 2% | 43% | 23% (7%) | 42% (28%) |
| All 20 years, a second random sample | ~100K | 12 | 57 | 2.5 | 2% | 12% | 26% (7%) | 47% (28%) |
| All 20 years, search-picked | ~100K | 12 | 48 | 3.0 | 2% | 23% | 23% (6%) | 51% (29%) |

## The original 6 subjects (0.5–1.2M tokens; the samples keep 1 in 6 to 1 in 12)

| Arm | Context per call | Subjects | Flips | Held (years) | Reversed within 6 months | Dated January | Agreement ±3 months (chance) | Agreement ±1 year (chance) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Full context, one call (the main run) | 0.5–3.2M | 6 | 32 | 2.62 | 0% | 9% | – | – |
| Full context, run again | 0.5–3.2M | 6 | 30 | 2.29 | 3% | 17% | 29% (6%) | 48% (32%) |
| Chunked: time slices + a merge call | ~100K each | 6 | 175 | 0.33 | 59% | 10% | 25% (12%) | 29% (25%) |
| All 20 years, random sample | ~100K | 6 | 27 | 2.0 | 4% | 33% | 27% (7%) | 44% (31%) |
| All 20 years, a second random sample | ~100K | 6 | 27 | 2.0 | 4% | 4% | 34% (7%) | 54% (31%) |
| All 20 years, search-picked | ~100K | 6 | 24 | 2.85 | 4% | 17% | 36% (7%) | 54% (29%) |

## 6 bigger subjects (1.7–3.2M tokens; the samples keep 1 in 17 to 1 in 33)

| Arm | Context per call | Subjects | Flips | Held (years) | Reversed within 6 months | Dated January | Agreement ±3 months (chance) | Agreement ±1 year (chance) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Full context, one call (the main run) | 0.5–3.2M | 6 | 25 | 2.83 | 0% | 24% | – | – |
| Full context, run again | 0.5–3.2M | 6 | 28 | 3.0 | 0% | 68% | 15% (8%) | 38% (26%) |
| Chunked: time slices + a merge call | ~100K each | 6 | 184 | 0.33 | 57% | 5% | 11% (9%) | 21% (18%) |
| All 20 years, random sample | ~100K | 6 | 29 | 2.95 | 0% | 52% | 19% (4%) | 41% (26%) |
| All 20 years, a second random sample | ~100K | 6 | 30 | 2.85 | 0% | 20% | 18% (7%) | 40% (29%) |
| All 20 years, search-picked | ~100K | 6 | 24 | 3.04 | 0% | 29% | 8% (8%) | 49% (24%) |

## Repeatability

The same kind of read twice, scored against each other the same way.

| Pair | Subjects | Agreement ±3 months (chance) | Agreement ±1 year (chance) |
|---|---:|---:|---:|
| Full context vs full context, run again | 12 | 23% (7%) | 43% (30%) |
| Random sample vs another random sample | 12 | 34% (7%) | 51% (30%) |

## Hand check: what are chunking's short-lived flips?

We sampled 12 chunked flips (original 6 subjects) whose new stance lasted under 6 months (seed 20261213) and read the comments each cites as its trigger, next to what full context said for that date. **9 of 12** are one or two threads' tone, or a swing between different products inside the subject, not a change in HN's overall view. **2** are real shifts that full context also marks, which chunking then reversed within months. 1 is unclear.

| Subject | Flip | Class | What the cited comments show |
|---|---|---|---|
| cloud-hosting-costs | 2021-04 | thread | Fly.io praised in one launch thread; three months later Hetzner price complaints flip it back |
| css-frameworks | 2018-09 | real | Tailwind's launch; full context starts its mixed phase in 2018-07. Chunking flips back to positive in 2019-02 |
| vcs-migrations | 2014-08 | thread | one 43-point 'Why Git sucks?' thread; full context: positive 2011-2016 |
| privacy-messengers | 2023-04 | thread | one 10-point thread about an army using Matrix; full context: negative 2022-10 to 2024-01 |
| vcs-migrations | 2023-11 | thread | Git UI complaints in the Firefox-moves-to-Git thread, inside full context's long 'Git is too hard' phase |
| web-servers | 2023-09 | thread | a 21-point Nginx Unit thread turned into Caddy vs nginx; full context: positive |
| privacy-messengers | 2021-04 | real | Signal's payments backlash; full context starts a skeptical phase the same month and holds it to 2022-09. Chunking flips back in 2021-07 |
| ai-coding-assistants | 2026-04 | unclear | Cursor 3 and usage-based billing threads; full context changes phase a month later |
| ai-coding-assistants | 2022-01 | thread | one thread of Copilot experience reports; full context: skeptical 2021-07 to 2022-05 |
| cloud-hosting-costs | 2026-02 | thread | a 24-point Heroku wind-down thread, while full context's phase is about Hetzner becoming the default |
| cloud-hosting-costs | 2013-04 | thread | a Heroku staff Q&A thread on routing; flips back a month later |
| cloud-hosting-costs | 2022-08 | thread | Heroku's free-tier removal: the same thread's grief and migration optimism became two flips in one month |

## Tried and dropped

- **Slice edges.** Chunked flips sit within a month of a slice edge 27% of the time, but full context's flips sit that close to the same edges 19% of the time without ever seeing them. On 32 flips, that gap is within noise.
- **Month-by-month stance.** Comparing which stance each arm gives every month came out near chance for every arm, including full context against its own rerun. The stance labels shift between runs even when the shape doesn't, so we don't use them.


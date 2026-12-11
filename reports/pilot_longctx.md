# Pilot: long-context tasks L1–L3 (Fri Dec 11, 16:20–16:35 JST)

Catalog: the development Judge (`runs/judge/dev_ge200_run1.json`). Dossiers are deterministic keyword selections over **all of HN, 2006 → Dec 2026**: raw comments in time order, each with its thread title and a parent snippet. No summaries.

| Task | Subject | Dossier | Time | Output (reasoning) | Result | Bad ids |
|---|---|---|---|---|---|---|
| L1 Did HN call it? | Quantum computing | 477K tokens: 723 prediction-cue, 264 retrospective-cue, 931 outcome comments | 462 s | 35K (32K) | 80 predictions: 12 came true, 5 came false, 23 partly, 39 unresolved, 1 model_knowledge | 0 (4 evidence ids older than the prediction dropped) |
| L2 Never fixed | IPv6 | 1,015K tokens: 3,239 complaint-cue comments | 496 s | 26K (24K) | 30 canonical issues: {'still_open': 25, 'fixed': 1, 'recurring': 1, 'faded': 3} | 0 |
| L3 Consensus flips | Editor wars (vim, emacs, neovim, vscode) | 2,688K tokens: 17,860 comments from the 3 top threads of every quarter | 296 s | 4K (3K) | 5 phases, 4 flips | 0 |

## Examples (to be spot-checked against the cited comments)

- **L1 consensus, quantum computing:** "HN got the broad limits right: no practical QC, no crypto break, only quadratic gains for symmetric crypto. It was most wrong in the 2010s, overtrusting D-Wave qubit counts and "a few years" timelines."
- **L2 fixed, IPv6:** `hn-ipv6` 2015-07 → 2024-01: "Hacker News lacked IPv6 until it was enabled in January 2024" (evidence 9816503, 10685772, 12900156)
- **L3 flip, editor wars, 2011-01:** positive > enthusiastic: "Threads moved from "pick either" to concrete demonstrations of Vim's editing grammar and Emacs's programmability." (trigger 2591102, 2911930, 4235876)
- **L3 flip, editor wars, 2015-04:** enthusiastic > mixed: "VS Code's launch and the Neovim fork gave alternatives that were free, fast and actively developed." (trigger 9459364, 10488188)
- **L3 flip, editor wars, 2019-01:** mixed > skeptical: "Emacs's own users published "Making Emacs Popular Again" critiques while VS Code threads framed it as the era's winner." (trigger 23107123, 24558788, 39189881)
- **L3 flip, editor wars, 2023-01:** skeptical > mixed: "Bram Moolenaar's death, VS Code fork restrictions and Emacs's LLM experiments shifted sympathy back toward established editors." (trigger 37048722, 40825146, 43788125)

## Notes

- The Judge's subject definitions are loose ("quantum computing" also listed gpu and tpu; "ipv6" also dns, bgp and tcp). For the pilot they were narrowed to the main entity. The final Judge prompt now asks for only the entities whose mentions belong in the dossier.
- **Integrity:** HN ids grow with time, so L1 outcome evidence must have a larger id than the prediction. A came_true/came_false/partly verdict without such evidence becomes `model_knowledge` and is kept out of headline numbers.
- **Output is small:** 4–35K tokens per subject, so all ~70 subject×task calls fit in a few slot-hours.

# Ablation arm D: 15 verdicts checked by hand

Arm D is the short-context pipeline: time-chunked slices find the predictions, then vector retrieval judges each from ~16K tokens of similar later comments. It settled 143 predictions with evidence ≥5 years later, against 68 for full context ([reports/ablation.md](ablation.md)). This file checks whether that extra volume is real.

**Sample:** 15 drawn at random (seed 20261212) from the 108 verdicts that D settled with evidence ≥5 years later and that full context did not judge. These are D's *extra* long-range verdicts. For each one, we read the full prediction comment and the cited later comments, and used the same rubric as the [40-item audit of full context](l1_audit.md).

**Auditor:** Claude Code (Opus 5.5). Not blind: we knew these came from arm D. Gio hasn't reviewed it yet.

## Result

| Category | Arm D extras (n=15) | Full context, 40-item audit |
|---|---:|---:|
| supported | 4 | 26 |
| strength off | 1 | 4 |
| not a forecast | 8 | 5 |
| wrong | 2 | 5 |

**4 of 15 supported; 8 of 15 weren't forecasts at all.** Most of D's extra volume is non-forecasts. The time slices tag opinions, complaints and descriptions as predictions. Then the judge, which had no way to say "this isn't a forecast", finds later comments on the same topic and calls it settled.

**Caveats.**
- The two samples aren't the same population. The full-context audit sampled all its judged verdicts; this one samples only D's extras with ≥5-year evidence.
- 15 items is small.
- **Part of the noise could be our prompt.** D's judge prompt was B's, and B was handed already-filtered predictions, so it never needed a reject option. Arm E reruns D with a `not_prediction` verdict.

## Arm E on the same 15

With the reject option, E answered `not_prediction` for **3 of the 8** non-forecasts (#2, #10, #12). It still judged the other 5. It also dropped one supported item (#15) entirely. On the 11 that E judged, 3 are supported. So the reject option helped a little, and the noise mostly stayed.

## All 15

| # | Subject | Prediction | Savant's claim (paraphrase) | D | Audit | Note |
|---:|---|---|---|---|---|---|
| 1 | vcs-migrations | [2020](https://news.ycombinator.com/item?id=21987574) | Future VCS needs semantic diffs, better submodules, and history-aware repo merging | partly | ◌ not a forecast | A wish list for a future VCS, not a forecast. The later comments are people wishing the same. |
| 2 | vcs-migrations | [2020](https://news.ycombinator.com/item?id=24265566) | Fossil's simple durable design persists, though single-file storage limits scale. | partly | ◌ not a forecast | Praise of Fossil's design philosophy. The cited comments are about large binaries, trunk naming and Git beating Fossil. |
| 3 | vcs-migrations | [2020](https://news.ycombinator.com/item?id=22311439) | Mercurial is impractical for most projects because Git owns tooling and hosting | came_true | ◌ not a forecast | A present-tense judgment ("I don't see the value… these days"). The later comments agree, but nothing was predicted. |
| 4 | vcs-migrations | [2016](https://news.ycombinator.com/item?id=10909333) | GitHub pull-request model won, but centralization and patch-workflow critiques persist. | partly | ◌ not a forecast | A description of how GitHub pull requests work. The claim is Savant's, not the commenter's. |
| 5 | vcs-migrations | [2017](https://news.ycombinator.com/item?id=15903293) | Later comments agree UI gripes alone do not unseat Git. | partly | ✅ supported | A real forecast (Git's successor won't win on UI). Git is still unseated, and later comments make the same argument. partly is fair while no successor exists. |
| 6 | sqlite-everywhere | [2017](https://news.ycombinator.com/item?id=13569301) | The readable-in-30-years bet looks safe, but the A350 support premise was later qualified | partly | ✗ wrong | The forecast (readable in 30 years) can't be judged yet. The evidence qualifies the premise, not the outcome. Should be unresolved. |
| 7 | sqlite-everywhere | [2010](https://news.ycombinator.com/item?id=1500220) | Firefox faded and IndexedDB disappointed, but Mozilla's stated motive was standards. | partly | ◐ strength off | A real forecast (web developers will abandon Firefox). The cited comments show IndexedDB disappointed, not that developers left Firefox. |
| 8 | cloud-hosting-costs | [2015](https://news.ycombinator.com/item?id=10248266) | Later HN still describes Heroku as running on AWS. | came_true | ✅ supported | "They will never be able to move Heroku off AWS." Comments in 2018 and 2026 say it still runs on AWS. |
| 9 | cloud-hosting-costs | [2020](https://news.ycombinator.com/item?id=23144683) | Vercel and Next.js remained major years later, despite growing criticism. | came_true | ◌ not a forecast | Answers to setup questions about Next.js and Yarn. Savant invented the forecast. |
| 10 | cloud-hosting-costs | [2017](https://news.ycombinator.com/item?id=13645494) | DigitalOcean bandwidth stayed far cheaper than AWS, though Hetzner later undercut DigitalOcean substantially. | partly | ◌ not a forecast | A present-tense price comparison. |
| 11 | cloud-hosting-costs | [2018](https://news.ycombinator.com/item?id=17518299) | Containers won, but idiot-proof persistence and GUI layers are still being asked for | partly | ◌ not a forecast | A first-hand complaint that containers are a hassle in production. No claim about the future. |
| 12 | sqlite-everywhere | [2018](https://news.ycombinator.com/item?id=16585336) | Go port exists but slow; Rust rewrite emerged; SQLite C memory-safety debate persists. | partly | ◌ not a forecast | "Rust would be a safer alternative… do we need to replace it?" An opinion and a rhetorical question. |
| 13 | vcs-migrations | [2013](https://news.ycombinator.com/item?id=5141399) | Git became the dominant DVCS monopoly, though many credit GitHub's network effect | came_true | ✅ supported | Worry that Git is becoming the DVCS monopoly. Later comments cite surveys showing ~94% share. |
| 14 | vcs-migrations | [2015](https://news.ycombinator.com/item?id=10347516) | Git and GitHub became dominant; Subversion and SourceForge faded, supporting derivative argument. | came_true | ✗ wrong | The forecast was developers moving from Windows to Mac and Linux. The evidence is about Git vs Subversion, a different subject. |
| 15 | vcs-migrations | [2016](https://news.ycombinator.com/item?id=11942300) | GitLab grew, hosting commoditized, but GitHub remained more popular. | partly | ✅ supported | A real forecast (GitLab will devalue GitHub and commoditize Git hosting). By 2021 GitLab was a "perfectly good alternative" but far less popular. partly fits. |

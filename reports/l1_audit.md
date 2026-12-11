# L1 audit: 40 verdicts checked by hand

A seeded random sample (seed 20261212) of 40 judged L1 predictions from run `v1_ge200_run1`: 20 from the four ablation subjects and 20 from the other 23. For each one, we read the full prediction comment and every comment Savant cited as outcome evidence, then asked two questions: is this a real forecast, and do the cited later comments support Savant's verdict?

**Auditor:** Claude Code (Opus 5.5), reading the comment texts from our items table. Gio hasn't reviewed it yet. Every row links to the prediction, so anyone can re-check it.

## Result

| Category | n | Meaning |
|---|---:|---|
| supported | 26 | A real forecast, and the cited later comments support the verdict |
| strength off | 4 | The right direction, but one step too cautious or too generous (e.g. `partly` where the evidence says `came_false`) |
| not a forecast | 5 | An opinion, complaint or description extracted as a prediction. The verdict is consistent with the evidence, but it shouldn't count |
| wrong | 5 | The verdict isn't supported, or the stance is misattributed |

**26/40 (65%) supported; 30/40 (75%) right direction; 5/40 (12%) wrong.**

## What went wrong, and what we changed

- **Evidence that's only a story title is weak.** 7 of the 40 cited only story titles (`#S`). Of those, 3 were wrong, 3 supported and 1 not a forecast. With at least one comment as evidence, 2 of 33 were wrong. The L1 report now counts title-only verdicts separately and gives the hit rate both with and without them.
- **Quoted text.** In one case (#5), Savant attributed the parent's argument, quoted with `>`, to the reply. That's a known hazard of HN threads. A future run could mark quoted lines in the dossier.
- **Horizons that haven't arrived yet.** Two `partly` verdicts (#10, #13) judged forecasts whose horizon hasn't passed. The prompt should say: if the stated horizon is still in the future, use `unresolved`.
- **Non-forecasts (5 of 40).** The prompt asks for "real, checkable predictions", but assessments and complaints still get through.

## All 40

| # | Subject | Prediction | Savant's claim (paraphrase) | Savant | Audit | Note |
|---:|---|---|---|---|---|---|
| 1 | sqlite-everywhere | [2013](https://news.ycombinator.com/item?id=5761365) | Nobody should use SQLite, not even for testing. | came_false | ◌ not a forecast | Advice, not a forecast. The later comments do show people happily testing on SQLite. |
| 2 | sqlite-everywhere | [2017](https://news.ycombinator.com/item?id=15171065) | A Go SQLite implementation will exist if c2go succeeds. | came_true | ✅ supported | A Go SQLite exists and is widely used (via a different transpiler), as the 2025 comment says. |
| 3 | sqlite-everywhere | [2013](https://news.ycombinator.com/item?id=6282190) | Concurrent writes cause severe SQLite slowdowns. | partly | ◌ not a forecast | An experience report about write load, not a forecast. |
| 4 | open-weight-models | [2023](https://news.ycombinator.com/item?id=36821201) | Llama 2 chat censorship will be bypassed by community uncensored finetunes. | came_true | ✅ supported | Community uncensored fine-tunes did take off. The cited evidence is about later models, so it's indirect. |
| 5 | open-weight-models | [2025](https://news.ycombinator.com/item?id=42840346) | Jevons paradox means efficiency gains will raise GPU demand. | came_true | ✗ wrong | Stance misattributed. The commenter argues GPU demand will falter; the Jevons argument is the parent's, quoted with '>'. By the cited 2026 comment, the commenter's own call came out false. |
| 6 | vcs-migrations | [2015](https://news.ycombinator.com/item?id=10475160) | SHA-1 is good enough; switching hashes is overengineering. | came_false | ✅ supported | Git did start moving off SHA-1 (hardened SHA-1 in 2017, a SHA-256 transition by 2026). |
| 7 | vcs-migrations | [2017](https://news.ycombinator.com/item?id=15820855) | The SHA-1 migration has no post-transition; old repos linger forever. | came_true | ✅ supported | Nine years later, Git 3 can still create SHA-1 repositories, as the cited 2026 comment says. |
| 8 | cloud-hosting-costs | [2010](https://news.ycombinator.com/item?id=1982605) | Salesforce ownership will drain talent and hurt Heroku customers | partly | ◐ strength off | The cited comments show a feature freeze, a 30% headcount drop and enterprise churn. That supports `came_true` more than `partly`. |
| 9 | open-weight-models | [2023](https://news.ycombinator.com/item?id=35603368) | Truly open models will flood in and make OpenAI's moat shallow. | came_true | ✅ supported | Open-weight models did multiply (Llama 3, the 2025 Chinese labs), per the cited comments. |
| 10 | open-weight-models | [2024](https://news.ycombinator.com/item?id=40294194) | Macs/iPads won't run frontier inference; multimodal agents stay data-center for five years. | partly | ✗ wrong | The 5-year horizon runs to 2029. The only evidence is a product-launch title, so this should be `unresolved`. (title-only evidence) |
| 11 | sqlite-everywhere | [2022](https://news.ycombinator.com/item?id=34196677) | Offline-first with WASM SQLite will have its Rails moment. | partly | ✗ wrong | The only evidence is a 'Sqlite3 WebAssembly' story title. It doesn't show offline-first apps having their 'Rails moment'. (title-only evidence) |
| 12 | vcs-migrations | [2013](https://news.ycombinator.com/item?id=6754033) | The DVCS field will settle on either Mercurial or Git. | came_true | ✅ supported | Git won, per the 2019 and 2026 comments. |
| 13 | open-weight-models | [2026](https://news.ycombinator.com/item?id=47544941) | Chinese open models will close once they catch up, like Meta. | partly | ◐ strength off | Five months later the cited comments show Chinese labs still releasing open weights. Too early to call it, and leaning `came_false`, not `partly`. |
| 14 | vcs-migrations | [2016](https://news.ycombinator.com/item?id=11164951) | Git-LFS is pre-alpha and will keep corrupting repositories. | partly | ◌ not a forecast | A complaint about Git LFS, not a forecast. The later comments do show the problems persisting. |
| 15 | sqlite-everywhere | [2023](https://news.ycombinator.com/item?id=36209558) | Local-first will become the default for many apps. | partly | ✅ supported | `partly`: local-first and SQLite in production grew, but it isn't the default. |
| 16 | sqlite-everywhere | [2016](https://news.ycombinator.com/item?id=12579418) | SQLite will be insufficient once a web app grows. | partly | ✅ supported | `partly`: the cited comments include a 5-year SQLite-only success story and an e-commerce failure. |
| 17 | vcs-migrations | [2024](https://news.ycombinator.com/item?id=40851424) | Git will not be replaced, though GitHub might be. | came_true | ✅ supported | Git hasn't been replaced as of 2026, while GitHub's reputation fell, per the cited comments. |
| 18 | vcs-migrations | [2016](https://news.ycombinator.com/item?id=12961728) | Git will still be a major player ten years from now. | came_true | ✅ supported | Git is still dominant 10 years later. |
| 19 | vcs-migrations | [2012](https://news.ycombinator.com/item?id=4221638) | GitHub will build its own Git GUI (or Git flavor). | came_true | ✅ supported | GitHub did keep building its own desktop Git client. |
| 20 | vcs-migrations | [2019](https://news.ycombinator.com/item?id=19944001) | Pijul will be a beginner-friendly, successful Git replacement. | came_false | ✅ supported | Pijul stayed niche, and the 2026 comments say so. |
| 21 | single-board-computers | [2014](https://news.ycombinator.com/item?id=7350367) | The Arduino community left for Raspberry Pi; nothing updated in two years | partly | ✗ wrong | An observation, not a forecast, and the evidence (Uno R4 in 2023, IDE work in 2022) shows Arduino kept going. `came_false` at best, not `partly`. |
| 22 | open-hardware-phones | [2019](https://news.ycombinator.com/item?id=20418161) | Purism ships L5 half-baked, nobody seriously uses it, it is their last phone. | partly | ◐ strength off | People use the Librem 5 as a daily driver in 2025, and a v2 shipped in 2026. 'Their last phone' came out false. Leaning `came_false`. |
| 23 | js-runtimes | [2024](https://news.ycombinator.com/item?id=39902440) | Securing a few server-side modules is easier than securing V8 JIT | partly | ◌ not a forecast | An argument about attack surface, not a forecast. |
| 24 | retrieval-injection | [2024](https://news.ycombinator.com/item?id=39383998) | RAG will be obsolete in a year or two. | came_false | ✅ supported | RAG is still in use in 2026, per the cited comments. |
| 25 | gpu-shortage | [2016](https://news.ycombinator.com/item?id=11650745) | Nvidia will keep dominating deep learning hardware. | came_true | ✅ supported | 98% data-center GPU share (2024) and the 'CUDA moat still alive' thread. (title-only evidence) |
| 26 | js-runtimes | [2011](https://news.ycombinator.com/item?id=2651235) | Erlang, Scala and Go will outlast Node.js | came_false | ✅ supported | By 2025–26 the cited comments call Node the default choice. |
| 27 | hobby-operating-systems | [2022](https://news.ycombinator.com/item?id=33387287) | SerenityOS and Ladybird will only grow in popularity. | partly | ✅ supported | `partly`: Ladybird grew and was spun out; SerenityOS lost its lead. |
| 28 | relational-db-default | [2012](https://news.ycombinator.com/item?id=4339420) | MySQL will dominate existing installs for the foreseeable future. | came_true | ✅ supported | Large companies still run MySQL in 2025. |
| 29 | cpu-rivalry | [2020](https://news.ycombinator.com/item?id=25227498) | the M1 range is really $3000-$4000 of computer for $1000 | partly | ✗ wrong | An assessment of value, not a forecast. The cited 2026 price-rise stories don't bear on it. (title-only evidence) |
| 30 | cpu-rivalry | [2020](https://news.ycombinator.com/item?id=23807534) | Apple's years of 64-bit ARM and ST lead will make these fast | came_true | ✅ supported | The M1 launched 4 months later and was fast. The evidence is story titles only, but correct. (title-only evidence) |
| 31 | single-board-computers | [2019](https://news.ycombinator.com/item?id=19104904) | The Pi Foundation is in trouble: old SoC, 1GB RAM limit, dated GPU | partly | ✅ supported | `partly`: the Pi 4 (2019) fixed the RAM limit, and the GPU criticism stood. |
| 32 | retrieval-injection | [2024](https://news.ycombinator.com/item?id=39810842) | The claim that RAG is dead is obviously wrong. | came_true | ✅ supported | RAG wasn't dead by 2026. |
| 33 | postgres-extensions | [2015](https://news.ycombinator.com/item?id=10446837) | Greenplum will be open sourced soon | came_true | ✅ supported | Greenplum was open-sourced in 2016, per a comment from someone at the company that released it. |
| 34 | single-board-computers | [2012](https://news.ycombinator.com/item?id=4236707) | Arduino won't stay at current specs; hardware bridges will be the killer app | partly | ✅ supported | `partly`: Arduino's specs did move on (Due, then the Uno Q SBC in 2025). |
| 35 | rust-ecosystem | [2021](https://news.ycombinator.com/item?id=26725805) | Rust breaks into graphics/gamedev within five years | partly | ✅ supported | `partly`: a few Rust games exist, but the 2025 comments report none in Steam's top 2000. |
| 36 | scientific-ml | [2021](https://news.ycombinator.com/item?id=27867481) | Open-sourcing AlphaFold2 will spawn many new applications. | came_true | ✅ supported | The claim is in the comment's second half. AlphaFold DB (2022) and AlphaFold 3 (2024) followed. (title-only evidence) |
| 37 | retrieval-injection | [2023](https://news.ycombinator.com/item?id=38120562) | RAG makes injection less relevant because retrieval filters the attack. | came_false | ✅ supported | The 2025 comments treat injection through retrieved data as a live risk. |
| 38 | federated-social | [2022](https://news.ycombinator.com/item?id=32627862) | Mastodon's lack of algorithmic content means it will never be mass-market. | came_true | ✅ supported | By 2024 Mastodon had under 1M monthly active users vs 275M on Threads. |
| 39 | chip-design | [2011](https://news.ycombinator.com/item?id=2745175) | AMD stays behind until 2013, then bloodbath; homogeneous by 2020. | partly | ◐ strength off | AMD stayed behind until Zen (2017), not 2013, so the timing was wrong. Leaning `came_false`. |
| 40 | js-runtimes | [2013](https://news.ycombinator.com/item?id=6247752) | Node offers no concurrent computation, only an event loop | partly | ◌ not a forecast | A description of Node's model, not a forecast. (title-only evidence) |

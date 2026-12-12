# Did HN call it? (L1, run `v1_ge200_run1`)

Generated 2026-12-11 22:31 UTC by `hns lc report`, with no model call. Source: one Savant call per subject over its full 2006 → 2026 dossier (`runs/longctx/v1_ge200_run1/L1`).

## How to read this

- Savant found the checkable predictions in each subject's history and judged each one against what HN itself said later, citing those later comments.
- **Integrity rules applied here:** outcome evidence must be **at least 90 days** after the prediction (HN ids and timestamps from our items table). A verdict left without such evidence becomes `too_soon`. A verdict with no in-context evidence at all is `model_knowledge`. Neither counts below.
- **Hit rate** = came_true ÷ (came_true + came_false). The figure in brackets counts `partly` as half.
- Claims are Savant's paraphrases (≤15 words), not quotes. Open the linked comment for the original.

## Totals

| | n |
|---|---:|
| Predictions Savant returned | 1148 |
| Dropped: politics filter | 2 |
| Dropped: username check | 0 |
| Dropped: no timestamp | 0 |
| Kept | 1146 |
| Evidence ids removed by the 90-day rule | 126 |
| Verdicts moved to `too_soon` | 74 |

| Verdict | n |
|---|---:|
| came_true | 240 |
| came_false | 193 |
| partly | 558 |
| unresolved | 63 |
| unclear | 3 |
| too_soon | 74 |
| model_knowledge | 15 |

**Judged against later HN evidence: 991. Hit rate: 55% (52%).**

Robustness: 145 of these verdicts cite only story titles as evidence. In a hand audit of 40 verdicts ([l1_audit.md](l1_audit.md)), title-only evidence was wrong 3 times in 7, and comment-backed evidence 2 times in 33. Without the title-only verdicts: 846 judged, hit rate 57% (53%).

## By era (the Judge's eras, by prediction date)

| Era | Years | Judged | true | false | partly | Hit rate |
|---|---|---:|---:|---:|---:|---:|
| The self-referential founding era | 2006–2009 | 35 | 10 | 9 | 16 | 53% (51%) |
| Gadgets, frameworks and the first Bitcoin sightings | 2010–2011 | 54 | 8 | 15 | 31 | 35% (44%) |
| Raspberry Pi, Rust and Docker arrive | 2012–2013 | 88 | 25 | 22 | 41 | 53% (52%) |
| Containers, microservices and deep learning | 2014–2015 | 51 | 15 | 11 | 25 | 58% (54%) |
| AlphaGo, WebAssembly and platform fatigue | 2016–2017 | 85 | 24 | 16 | 45 | 60% (55%) |
| Privacy, self-hosting and the platform-power backlash | 2018–2019 | 98 | 21 | 15 | 62 | 58% (53%) |
| Remote work, M1 Macs and the homelab boom | 2020–2021 | 215 | 49 | 44 | 122 | 53% (51%) |
| The generative AI shock | 2022–2023 | 225 | 63 | 38 | 124 | 62% (56%) |
| AI everywhere and the platform backlash | 2024 | 75 | 16 | 13 | 46 | 55% (52%) |
| Reasoning models, agents and open weights | 2025 | 43 | 5 | 8 | 30 | 38% (47%) |
| The AI-saturated front page | 2026 | 22 | 4 | 2 | 16 | 67% (55%) |

## By subject

| Subject | Judged | true | false | partly | unresolved | excluded | Hit rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| JavaScript runtimes | 111 | 22 | 24 | 65 | 0 | 1 | 48% (49%) |
| Federated social networks | 104 | 40 | 16 | 48 | 1 | 14 | 71% (62%) |
| Single-board computers | 72 | 20 | 7 | 45 | 1 | 7 | 74% (59%) |
| Retrieval and prompt injection | 54 | 15 | 5 | 34 | 5 | 6 | 75% (59%) |
| GPU shortage | 49 | 15 | 17 | 17 | 1 | 5 | 47% (48%) |
| Version control migrations | 49 | 16 | 9 | 24 | 1 | 0 | 64% (57%) |
| AI coding assistants | 46 | 9 | 11 | 26 | 7 | 6 | 45% (48%) |
| Open-weight models | 44 | 5 | 10 | 29 | 0 | 19 | 33% (44%) |
| SQLite everywhere | 39 | 8 | 3 | 28 | 4 | 3 | 73% (56%) |
| Remote work culture | 37 | 1 | 6 | 30 | 0 | 0 | 14% (43%) |
| The default relational database | 35 | 6 | 13 | 16 | 0 | 1 | 32% (40%) |
| Rust ecosystem | 33 | 6 | 11 | 16 | 2 | 0 | 35% (42%) |
| Open-hardware phones | 32 | 8 | 3 | 21 | 7 | 0 | 73% (58%) |
| Chip design | 29 | 7 | 8 | 14 | 0 | 3 | 47% (48%) |
| CPU rivalry | 28 | 10 | 9 | 9 | 0 | 6 | 53% (52%) |
| Local-first data | 28 | 2 | 0 | 26 | 2 | 1 | 100% (54%) |
| Scientific machine learning | 27 | 9 | 1 | 17 | 4 | 3 | 90% (65%) |
| Portable gaming hardware | 26 | 5 | 8 | 13 | 6 | 4 | 38% (44%) |
| Postgres extensions | 25 | 8 | 2 | 15 | 5 | 1 | 80% (62%) |
| Game-playing AI | 23 | 8 | 2 | 13 | 2 | 2 | 80% (63%) |
| Cloud hosting costs | 20 | 6 | 2 | 12 | 1 | 0 | 75% (60%) |
| Programming language shootouts | 17 | 3 | 4 | 10 | 3 | 0 | 43% (47%) |
| Go ecosystem | 14 | 3 | 7 | 4 | 5 | 0 | 30% (36%) |
| Hobby operating systems | 14 | 4 | 3 | 7 | 2 | 0 | 57% (54%) |
| JavaScript framework churn | 14 | 1 | 7 | 6 | 1 | 1 | 12% (29%) |
| Analytics databases | 11 | 3 | 1 | 7 | 5 | 6 | 75% (59%) |
| LLM landscape | 10 | 0 | 4 | 6 | 1 | 0 | 0% (30%) |

## Longest-range calls

Resolved predictions with the longest gap between the prediction and its latest cited outcome.

| Subject | Predicted | Claim (paraphrase) | Verdict | Settled by |
|---|---|---|---|---|
| Version control migrations | 2008, [154360](https://news.ycombinator.com/item?id=154360) | Git was going to win the version-control race. | came_true | [4854764](https://news.ycombinator.com/item?id=4854764), [20746042](https://news.ycombinator.com/item?id=20746042), [43617020](https://news.ycombinator.com/item?id=43617020) |
| Hobby operating systems | 2009, [883568](https://news.ycombinator.com/item?id=883568) | Haiku-like systems are the future of computing. | came_false | [2069693](https://news.ycombinator.com/item?id=2069693), [23471305](https://news.ycombinator.com/item?id=23471305), [49504410](https://news.ycombinator.com/item?id=49504410) |
| Single-board computers | 2009, [622838](https://news.ycombinator.com/item?id=622838) | Whoever invents the mass-market device will have learned on Arduino | came_true | [46008327](https://news.ycombinator.com/item?id=46008327), [45508394](https://news.ycombinator.com/item?id=45508394) |
| SQLite everywhere | 2009, [563847](https://news.ycombinator.com/item?id=563847) | SQLite will gain popularity for developer convenience. | came_true | [40656152](https://news.ycombinator.com/item?id=40656152), [45467162](https://news.ycombinator.com/item?id=45467162) |
| Version control migrations | 2010, [1136790](https://news.ycombinator.com/item?id=1136790) | Git will be a niche tool; Mercurial or a new DVCS will win. | came_false | [4854764](https://news.ycombinator.com/item?id=4854764), [6632773](https://news.ycombinator.com/item?id=6632773), [20746042](https://news.ycombinator.com/item?id=20746042) |
| Go ecosystem | 2009, [965271](https://news.ycombinator.com/item?id=965271) | Betting early on Go pays off if it becomes popular; risk it never takes off | came_true | [12921230](https://news.ycombinator.com/item?id=12921230), [45933670](https://news.ycombinator.com/item?id=45933670) |
| JavaScript runtimes | 2010, [2045119](https://news.ycombinator.com/item?id=2045119) | JavaScript will be a major server-side player within two years thanks to Node | came_true | [44780339](https://news.ycombinator.com/item?id=44780339), [50020751](https://news.ycombinator.com/item?id=50020751) |
| JavaScript runtimes | 2011, [2651235](https://news.ycombinator.com/item?id=2651235) | Erlang, Scala and Go will outlast Node.js | came_false | [44780339](https://news.ycombinator.com/item?id=44780339), [50020751](https://news.ycombinator.com/item?id=50020751) |
| Go ecosystem | 2010, [1629913](https://news.ycombinator.com/item?id=1629913) | If there is anything to Go, it will eventually become widely used | came_true | [12921230](https://news.ycombinator.com/item?id=12921230), [45933670](https://news.ycombinator.com/item?id=45933670) |
| Cloud hosting costs | 2010, [1983539](https://news.ycombinator.com/item?id=1983539) | Nobody will use Heroku five years from now | came_false | [9583546](https://news.ycombinator.com/item?id=9583546), [10415199](https://news.ycombinator.com/item?id=10415199), [46984712](https://news.ycombinator.com/item?id=46984712) |
| Chip design | 2009, [472644](https://news.ycombinator.com/item?id=472644) | Nvidia will never seriously compete with Intel. | came_false | [39198126](https://news.ycombinator.com/item?id=39198126) |
| Cloud hosting costs | 2010, [1983502](https://news.ycombinator.com/item?id=1983502) | Heroku's one-size model gets painfully expensive as you scale | came_true | [26782045](https://news.ycombinator.com/item?id=26782045), [32596367](https://news.ycombinator.com/item?id=32596367), [45617224](https://news.ycombinator.com/item?id=45617224) |
| The default relational database | 2010, [1869150](https://news.ycombinator.com/item?id=1869150) | The whole community will rally behind a MySQL fork. | came_false | [44126321](https://news.ycombinator.com/item?id=44126321) |
| The default relational database | 2010, [1877286](https://news.ycombinator.com/item?id=1877286) | Within five years Oracle will make Java and MySQL commercial-only. | came_false | [5880330](https://news.ycombinator.com/item?id=5880330), [44126321](https://news.ycombinator.com/item?id=44126321) |
| GPU shortage | 2008, [304538](https://news.ycombinator.com/item?id=304538) | GPUs will become more general-purpose through CUDA. | came_true | [31984421](https://news.ycombinator.com/item?id=31984421) |
| Postgres extensions | 2009, [1006905](https://news.ycombinator.com/item?id=1006905) | 2010 will be the year shops start trying PostgreSQL | came_true | [37069338](https://news.ycombinator.com/item?id=37069338) |
| Single-board computers | 2009, [622776](https://news.ycombinator.com/item?id=622776) | BeagleBoard is more promising than Arduino | came_false | [33073984](https://news.ycombinator.com/item?id=33073984) |
| Rust ecosystem | 2012, [4345450](https://news.ycombinator.com/item?id=4345450) | Rust's survival five years out is doubtful | came_false | [9552218](https://news.ycombinator.com/item?id=9552218), [46213850](https://news.ycombinator.com/item?id=46213850) |
| Rust ecosystem | 2012, [4579657](https://news.ycombinator.com/item?id=4579657) | Go or Rust won't replace C/C++ for the foreseeable future | came_true | [46214397](https://news.ycombinator.com/item?id=46214397) |
| Chip design | 2011, [2087540](https://news.ycombinator.com/item?id=2087540) | Intel will reach 5GHz+ soon. | came_true | [39740034](https://news.ycombinator.com/item?id=39740034) |

## Savant's one-line verdict per subject

Each subject's final CONSENSUS line, written by Savant after reading the whole history.

- **AI coding assistants:** HN was directionally right that AI coding assistants would be adopted and useful, but wrong about pace and replacement. Skeptics underestimated adoption and capability; boosters overestimated autonomy. Predictions were most wrong around 2023-2024, swinging between "just autocomplete" and imminent replacement.
- **Analytics databases:** HN was broadly right that ClickHouse would dominate real-time analytics and DuckDB would become a default local OLAP engine. It was most wrong in 2018-2020, doubting ClickHouse's clustering and durability and DuckDB's production seriousness; later threads mostly corrected those claims.
- **Chip design:** HN was most wrong in the early era: it repeatedly predicted an Apple ARM switch within 3-5 years (it took about ten) and treated Intel as invincible, while correctly sensing ARM's long rise and Intel's eventual process erosion.
- **Cloud hosting costs:** HN underestimated Heroku early: 2007-2010 predictions that it was only for toy apps and would vanish were wrong. From about 2013 on, predictions of high cost, stagnation under Salesforce and eventual decline proved largely accurate.
- **CPU rivalry:** HN mostly got the direction right: Apple's ARM switch succeeded, x86 lost share slowly, and ARM Windows followed. It was most wrong just before launch, underestimating M1, and in 2021 overestimating how fast rivals would collapse.
- **Federated social networks:** Predictions split: the 2017-18 "Mastodon will crash" calls were wrong, while "federation won't go mainstream" held. HN was most wrong in 2022-23, repeatedly crowning Mastodon as Twitter's heir while dismissing Bluesky, which then grew.
- **Game-playing AI:** HN mostly got the direction right - Go fell, humans stayed behind - but timing swung wildly: 2016 estimates of 5-10 years collapsed within months. It was most wrong in 2016-17, calling AlphaGo incremental when AlphaZero soon beat Stockfish.
- **Go ecosystem:** HN was most wrong in 2009-2016, predicting Go would fail or never get generics; it instead became a durable server language. Claims it would replace C/C++ or end the JVM also missed. Later predictions remain open.
- **GPU shortage:** HN predicted Nvidia's downfall for two decades and was mostly wrong; CUDA and AI demand kept winning. Worst era: 2012-16, backing Intel or OpenCL. 4090 power rumors also missed.
- **Hobby operating systems:** HN was most wrong in the early era, overrating Haiku as the future; later comments were rightly skeptical. Haiku stayed niche, SerenityOS split into Ladybird, and Redox remained small, so most "next big OS" predictions failed.
- **JavaScript framework churn:** HN repeatedly predicted the incumbent front-end framework would die within a few years, and was mostly wrong: React dominated for over a decade. Predictions were least accurate from 2014-2019, when churn felt fastest; early jQuery-era calls aged better.
- **JavaScript runtimes:** HN was right that JavaScript would keep growing and Node would dominate, but repeatedly wrong about specific winners and timing: Erlang, Python's demise, Deno replacing Node, Bun winning. It was most wrong in 2011-2016 hype and 2020-2024 Deno/Bun forecasts.
- **Programming language shootouts:** HN's predictions were mixed but mostly directionally right: JavaScript and Rust grew, Ruby and Python did not die. HN was most wrong in 2009-2010 about Python 3 migration speed and Ruby's decline.
- **LLM landscape:** HN was repeatedly too pessimistic about GPT capability: from 2019 to 2024 commenters predicted walls, dead ends and a hype peak, while 2026 threads treat those as outdated. Predictions about search and spam disruption aged better.
- **Local-first data:** HN was broadly right that CRDTs would spread into databases and collaborative tools. It was most wrong in 2012-2019, over-optimistic that CRDTs would preserve user intent and make local-first software mainstream, while under-rating their performance.
- **Open-hardware phones:** HN mostly expected Linux phones to stay niche, and those predictions aged best. Early optimism about PinePhone becoming a daily driver was wrong, and both 2019 shipping-soon and 2021 mainstream-in-two-years calls were the biggest misses.
- **Open-weight models:** HN's open-weight predictions were mixed: 2023–24 takes badly underestimated local-model progress and often wrote off Llama.cpp or overrated OpenAI's fragility; 2025–26 estimates of a 6–12 month open/closed gap held up better.
- **Portable gaming hardware:** HN was mostly right that the Steam Deck would stay niche, not threaten Nintendo, and move Linux only gradually. It was most wrong in 2021-22, overestimating anti-cheat fixes, quick 5% Linux share and fast hardware refreshes.
- **Postgres extensions:** HN was mostly right that PostgreSQL would dominate new development, but repeatedly premature in declaring MySQL dead and in betting on NoSQL; it was most wrong between 2010 and 2015, and optimistic about how easily HA and sharding would arrive.
- **The default relational database:** HN's database predictions were mixed: early NoSQL and MySQL-dominance bets often aged poorly, while later bets on SQLite, Postgres and vector search inside Postgres mostly held. The 2010-2014 era was least accurate.
- **Remote work culture:** HN was split and mostly half-right: optimists overstated a permanent office exodus, RTO pessimists overstated a full return. Predictions from the 2020-2022 pandemic years were most wrong, in both directions.
- **Retrieval and prompt injection:** HN was largely right that prompt injection remains unsolved, and repeatedly wrong that RAG would die. Its weakest era was 2024, when context-window obituaries for RAG and easy injection fixes were both widely predicted.
- **Rust ecosystem:** Across eras HN was most wrong in the early 2010s: skeptics doubted Rust would survive while enthusiasts predicted game-dev dominance and imminent 1.0. Later predictions about C/C++ coexistence and crate supply-chain risk aged best.
- **Scientific machine learning:** Overall HN was directionally right but imprecise: it predicted replication, open sourcing, and a Nobel, yet underestimated pharma uptake and overstated how fully folding was solved. It was most wrong in 2020-2022 claims about novel folds and drug discovery.
- **Single-board computers:** HN got adoption right: the Pi and Arduino became ubiquitous and cheap hardware exploded. It was most wrong in 2011-2016, dismissing the Pi as overhyped or doomed. Openness, pricing and Arduino's fate remain contested.
- **SQLite everywhere:** HN was right that SQLite would keep gaining popularity and remain readable, and wrong when it dismissed it for production or predicted no credible fork; it was most wrong in the 2009-2014 "toy database" era.
- **Version control migrations:** HN was accurate about Git's staying power and repeatedly wrong about its replacement, betting on Mercurial, patch-theory VCSs or "something new" from 2010 to 2017; the 2016-2017 "Git will be ancient history" wave aged worst.

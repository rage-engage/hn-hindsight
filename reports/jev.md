# New to the model: what Savant worked out about Jev from HN alone

Jev launched on Hacker News on 2026-09-15 ("Introducing System One Models and Jev", 1,989 points), after the training data of both SubQ Savant and the harness model ends. `hns newtech build` collected everything HN said about it: the full threads of the 52 Jev stories with 20+ points, plus every other comment naming it. That's 975 threads and 5,857 items, ~421K tokens, in time order after a weekly count table. `hns newtech run` then made **one call** (420,225 tokens in, 149 s, $0.05). It used no web search and no list of names to look for.

**Checks:** 2 cited ids weren't in the context. For the lines marked *spot-checked*, we opened the cited story or comment and it was about that point; not every detail was verified. One line is *corrected*: it named a person (our rules leave individuals out) and cited an unrelated comment. One line is an *inference*: the cited thread asks what "noul" means, and "Bernoulli" is Savant's guess.

## What it is

- Decision model from TypeSafe AI: you give it a state and typed questions, and it returns a probability and confidence for each option without writing any text. *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49717558) [2026-09](https://news.ycombinator.com/item?id=49718261) [2026-09](https://news.ycombinator.com/item?id=49891203) [2026-09](https://news.ycombinator.com/item?id=49800574)

## Who

- TypeSafe AI, a startup; Jev launched publicly on Hacker News on 2026-09-15. *(corrected)* [2026-09](https://news.ycombinator.com/item?id=49717558)

## How it works

- It processes one shared input and many independent questions in a single forward pass, answering them in parallel instead of generating tokens one by one. [2026-09](https://news.ycombinator.com/item?id=49812769) [2026-09](https://news.ycombinator.com/item?id=49800574)
- Answers are bounded by the caller's options: sequential strings are disallowed so everything can be computed in parallel, which is why output tokens cost nothing. [2026-09](https://news.ycombinator.com/item?id=49717558)
- The primitives are choice (one of N), score (a point on ordered criteria) and noul (a Bernoulli yes probability), all returned as probabilities; up to 255 answers per call. *(inference)* [2026-09](https://news.ycombinator.com/item?id=49718261) [2026-10](https://news.ycombinator.com/item?id=50176873) [2026-09](https://news.ycombinator.com/item?id=49717558)
- TypeSafe says it is trained with RLCD, Reinforcement Learning for Calibrated Decisions, which optimises the probabilities against outcomes rather than upweighting whole reasoning traces. *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49829625) [2026-09](https://news.ycombinator.com/item?id=49859957) [2026-10](https://news.ycombinator.com/item?id=49933476)

## The family it grouped

- Laya — competitor — Open-weight ModernBERT-based decision model billed as the open Jev alternative; weaker zero-shot and tiny context. *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49765348) [2026-09](https://news.ycombinator.com/item?id=49848269) [2026-09](https://news.ycombinator.com/item?id=49805823)
- OpenJev — clone — Community reimplementations of the Jev interface on ordinary or diffusion LLMs; several unrelated projects share the name. [2026-09](https://news.ycombinator.com/item?id=49752041) [2026-09](https://news.ycombinator.com/item?id=49731282)
- DiffusionGemma Jev mode (Djev) — derivative — Applies Jev-style option scoring to a diffusion model, with a vLLM pull request. [2026-09](https://news.ycombinator.com/item?id=49734375) [2026-09](https://news.ycombinator.com/item?id=49762547) [2026-09](https://news.ycombinator.com/item?id=49872836)
- Kev — clone — Tiny Jev-like decision model family fine-tuned on Qwen3.5. [2026-09](https://news.ycombinator.com/item?id=49783999)
- Clef — competitor — Cloudflare's open-weight decision models, priced near Jev but slower in several tests. *(spot-checked)* [2026-10](https://news.ycombinator.com/item?id=49923692) [2026-10](https://news.ycombinator.com/item?id=49975067)
- OpenAI Decisions API — competitor — OpenAI's decision endpoint built on GPT-6 Luna, notable for accepting image input. *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49896979) [2026-10](https://news.ycombinator.com/item?id=49984025)
- Microsoft-Decision-1 — competitor — Post-trained Qwen3.5-9B decision model priced per token the same as Jev. *(spot-checked)* [2026-10](https://news.ycombinator.com/item?id=50024913) [2026-11](https://news.ycombinator.com/item?id=50548021)
- Gemini Decisions API — competitor — Google's decision model API, credited with better calibration but a higher price. [2026-11](https://news.ycombinator.com/item?id=50456791) [2026-11](https://news.ycombinator.com/item?id=50470335)
- Jeff — derivative — Open 0.8B/2B decision models on Qwen and Gemma, deciding in tens of milliseconds. [2026-09](https://news.ycombinator.com/item?id=49883844)

## What HN compared it to

- BERT and ModernBERT zero-shot classifiers — older encoders need task-specific fine-tuning; Jev is pitched as general zero-shot *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49765348) [2026-09](https://news.ycombinator.com/item?id=49891203)
- LLM structured outputs and constrained decoding — format is guaranteed, but probabilities are not calibrated and costs are higher *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49891203) [2026-10](https://news.ycombinator.com/item?id=49933476)
- Traditional ML such as XGBoost or logistic regression on embeddings — often more accurate once trained, but need labelled data per task [2026-09](https://news.ycombinator.com/item?id=49768899) [2026-09](https://news.ycombinator.com/item?id=49858795)
- Other decision models (Luna, Mercury Decide, Clef) — compared head to head on price, latency and accuracy [2026-10](https://news.ycombinator.com/item?id=49931514) [2026-10](https://news.ycombinator.com/item?id=49984025) [2026-10](https://news.ycombinator.com/item?id=49975067)
- Dropbox versus rsync — packaging an existing capability into something people can actually use [2026-10](https://news.ycombinator.com/item?id=50233779) [2026-09](https://news.ycombinator.com/item?id=49848269)

## What people used it for

- General-purpose zero-shot classification and routing in pipelines [2026-10](https://news.ycombinator.com/item?id=50072702) [2026-11](https://news.ycombinator.com/item?id=50470591)
- Email triage and tagging *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49891203) [2026-10](https://news.ycombinator.com/item?id=50130049)
- Browser and computer-use agents choosing one action per step [2026-10](https://news.ycombinator.com/item?id=50181149) [2026-09](https://news.ycombinator.com/item?id=49733647)
- Model and reasoning-effort routing for coding agents [2026-10](https://news.ycombinator.com/item?id=50156970) [2026-09](https://news.ycombinator.com/item?id=49880075)
- Moderation and spam filtering [2026-09](https://news.ycombinator.com/item?id=49870654) [2026-10](https://news.ycombinator.com/item?id=50302722)
- Labelling data and running evals as a judge [2026-09](https://news.ycombinator.com/item?id=49780849) [2026-10](https://news.ycombinator.com/item?id=50026409)
- Game demos, including Doom and Pokémon Red [2026-09](https://news.ycombinator.com/item?id=49717558) [2026-09](https://news.ycombinator.com/item?id=49845172)
- Code review and semantic linting [2026-09](https://news.ycombinator.com/item?id=49757757) [2026-09](https://news.ycombinator.com/item?id=49843708)

## Doubts

- "Can't hallucinate" is misleading; type safety is not factual correctness, so it can be confidently wrong [2026-09](https://news.ycombinator.com/item?id=49717558) [2026-10](https://news.ycombinator.com/item?id=50106023)
- Coin flips and dice go badly, for example about 83% on face 1 of a fair die *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49816899) [2026-09](https://news.ycombinator.com/item?id=49830385)
- Calibration does not transfer automatically; probabilities need rechecking on your own data [2026-10](https://news.ycombinator.com/item?id=50176082)
- Reordering the list of options changes the returned probabilities [2026-09](https://news.ycombinator.com/item?id=49765813) [2026-10](https://news.ycombinator.com/item?id=49992182)
- Architecture, size and training details are undisclosed, and TypeSafe avoids public benchmarks [2026-10](https://news.ycombinator.com/item?id=50205651) [2026-10](https://news.ycombinator.com/item?id=49933476)
- Sceptics argue it is a small Qwen fine-tune rather than a new paradigm *(spot-checked)* [2026-09](https://news.ycombinator.com/item?id=49757649) [2026-11](https://news.ycombinator.com/item?id=50648823)
- A December thread on a marketing agency's case study said Jev's launch was a paid campaign on X; commenters asked whether its HN attention was organic. *(spot-checked)* [2026-12](https://news.ycombinator.com/item?id=50772169) [2026-12](https://news.ycombinator.com/item?id=50772323) [2026-12](https://news.ycombinator.com/item?id=50772581)

## Reception

- 2026-09-15 — 2026-12-10 — mixed — Enormous launch excitement, then clones and calibration doubts; later threads treat it as useful but oversold. 

## What the context doesn't settle

- Jev's actual architecture, parameter count and base model. 
- Whether its calibration holds outside its training distribution. 
- Its accuracy against independently trained task-specific classifiers. 
- How much of the Hacker News attention was organic rather than promoted. 

## Our own miss

AI Pulse never saw Jev. Its comment selection used a fixed list of known AI names, and "System One models" matched none of them. The Judge did catalogue Jev, "the small decision-model family", because it read every 200+ point story in one context instead of searching for names. The Judge did, though, group Jev with Copilot and Cursor as coding assistants, which is a stretch.


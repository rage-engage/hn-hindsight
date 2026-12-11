# L1–L3 subjects (final Judge `v1`, curated)

The Judge proposed 67 subjects. Gio approved curating them (Dec 11, 17:55 JST): drop duplicates and mismatches, narrow single-focus subjects to their main entity, and keep comparisons as the Judge defined them.
**58 subjects; 27 L1 + 47 L2 + 39 L3 = 113 calls.** Catalog: `runs/judge/v1_curated.json`.

## Edits

| Edit | Subject | Entities | Why |
|---|---|---|---|
| narrow | analytics-databases | clickhouse, duckdb, sqlite → clickhouse, duckdb | single-focus subject |
| narrow | privacy-messengers | signal, matrix, tor → signal, matrix | single-focus subject |
| narrow | repairable-laptops | framework-laptop, apple-silicon → framework-laptop | single-focus subject |
| drop | gpu-compute-stack | webgpu, rtx-4090, nvidia | overlaps chip-design and gpu-shortage |
| narrow | hardware-hacking | flipper-zero, arduino, raspberry-pi → flipper-zero | single-focus subject |
| narrow | local-first-data | crdt, sqlite → crdt | single-focus subject |
| narrow | oss-sustainability | open-source, github, gitlab → open-source | single-focus subject |
| narrow | php-legacy | php, ruby, python → php | single-focus subject |
| narrow | perl-decline | perl, python, ruby → perl | single-focus subject |
| drop | cli-editors | vim, neovim, emacs, helix, zed | duplicate of editor-wars |
| narrow | data-science-workflows | python, julia, duckdb → julia | single-focus subject |
| drop | ml-frameworks | gpt, llama, qwen, deepseek | misnamed; same entities as llm-landscape / open-weight-models |
| drop | self-hosting | linux, docker, postgres, hetzner | no self-hosting entity; linux+docker+postgres+hetzner would be dominated by linux |
| drop | file-sync | bittorrent, ipfs, tor | duplicate of p2p-file-sharing |
| drop | digital-preservation | bittorrent, ipfs, tor, codeberg | entities (bittorrent, ipfs, tor, codeberg) don't match the subject |
| narrow | rust-ecosystem | rust, tauri → rust | single-focus subject |
| narrow | go-ecosystem | go, docker, kubernetes, terraform → go | single-focus subject |
| narrow | postgres-extensions | postgres, duckdb, clickhouse → postgres | single-focus subject |
| narrow | sqlite-everywhere | sqlite, duckdb, crdt → sqlite | single-focus subject |
| drop | startup-tooling | stripe, supabase, vercel, netlify, fly-io, heroku | overlaps cloud-hosting-costs and payments |
| narrow | gpu-shortage | rtx-4090, nvidia, hetzner → nvidia, rtx-4090 | single-focus subject |
| narrow | local-ai | llama, qwen, deepseek, rtx-4090 → llama, qwen, deepseek | single-focus subject |
| tasks | local-ai | L1, L2 → L2 | avoid a duplicate L1 |
| drop | prompting | gpt, claude, rag, prompt-injection | overlaps retrieval-injection and llm-landscape |
| drop | agent-tooling | cursor, copilot, jev, fable | same entities as ai-coding-assistants |

## Final subjects

| Subject | Tasks | Entities | Why (Judge) |
|---|---|---|---|
| editor-wars | L2 L3 | vim, neovim, emacs, vscode, sublime-text, atom, zed, helix | HN has debated editors for two decades and its consensus has repeatedly flipped. |
| javascript-framework-churn | L1 L2 L3 | react, vue, angular, svelte, jquery, nextjs | Framework choice is a recurring proxy for HN's views on complexity and longevity. |
| css-frameworks | L2 L3 | bootstrap, tailwindcss | HN has fought the semantic-vs-utility CSS war for over a decade. |
| relational-db-default | L1 L2 L3 | postgres, mysql, sqlite | Database choice threads are among HN's longest-running technical arguments. |
| nosql-vs-sql | L3 | mongodb, postgres, redis | HN's consensus on schemaless storage visibly changed after production war stories. |
| analytics-databases | L1 L2 | clickhouse, duckdb | The line between embedded analytics and data warehouses keeps moving. |
| container-runtime-wars | L2 L3 | docker, podman, kubernetes | HN moved from loving containers to resenting their operational overhead. |
| infra-as-code | L2 L3 | terraform, ansible | Every infrastructure thread eventually becomes a debate about state and idempotence. |
| web-servers | L2 L3 | nginx, apache-http, caddy | Reverse proxies are where HN's configuration aesthetics show up. |
| distributed-systems-reading | L2 | kafka, rabbitmq, prometheus, grafana | HN keeps returning to logs, queues and metrics as the boring core of distributed systems. |
| vcs-migrations | L1 L2 L3 | git, mercurial, fossil, jujutsu | VCS debates reveal how HN thinks about history, branching and complexity. |
| forge-centralization | L2 L3 | github, gitlab, sourcehut, codeberg, forgejo | Code hosting is both infrastructure and community, and HN argues about both. |
| terminal-productivity | L2 | tmux, bash, zsh, fish, powershell | Shell and terminal setup threads are perennial HN favorites. |
| privacy-messengers | L2 L3 | signal, matrix | HN debates the tradeoffs between usability, federation and anonymity. |
| federated-social | L1 L2 L3 | mastodon, bluesky, activitypub | The fediverse is HN's favorite long-running alternative-social experiment. |
| p2p-file-sharing | L2 L3 | bittorrent, ipfs | HN has followed both the practical and ideological sides of P2P. |
| hobby-operating-systems | L1 L2 | haiku, serenityos, redox | HN loves a from-scratch OS and keeps track of them for years. |
| bsd-vs-linux | L2 L3 | linux, freebsd, openbsd, netbsd | The BSDs are a persistent minority report on Linux's design. |
| virtualization | L2 | qemu, virtualbox | HN uses both for development and argues about which is less painful. |
| single-board-computers | L1 L2 | raspberry-pi, arduino | Maker hardware is one of HN's most durable hobby topics. |
| repairable-laptops | L2 L3 | framework-laptop | It captures the tension between repair and raw performance. |
| open-hardware-phones | L1 L2 L3 | pinephone, librem5 | HN has tracked Linux phones through years of promises and disappointment. |
| portable-gaming | L1 L2 | steam-deck, playdate | Both are small-hardware stories that HN followed from announcement to maturity. |
| cpu-rivalry | L1 L3 | amd-ryzen, intel-core, apple-silicon | Benchmark threads are a staple, and the winner keeps changing. |
| e-ink-devices | L2 | kindle, remarkable | HN wants a paper replacement and keeps finding the tradeoffs annoying. |
| hardware-hacking | L2 | flipper-zero | The joy of small programmable hardware recurs in HN threads. |
| cloud-hosting-costs | L1 L2 L3 | hetzner, digitalocean, heroku, fly-io, vercel, netlify, supabase | HN's default advice shifted from cloud to VPS and back to managed platforms. |
| payments | L2 L3 | stripe, paypal | Payment processor stories are some of HN's angriest and most practical threads. |
| llm-landscape | L1 L2 L3 | gpt, chatgpt, claude, gemini, llama | This is the central technical conversation of the last five years. |
| open-weight-models | L1 L3 | llama, deepseek, qwen | HN cares deeply about what can actually be run locally. |
| image-generation | L2 L3 | stable-diffusion, dalle | Art generation brought a new set of HN arguments about quality and ownership. |
| game-playing-ai | L1 | alphago | AlphaGo is still the reference point for AI beating humans at a hard game. |
| scientific-ml | L1 L3 | alphafold | Protein folding is the benchmark case for AI as a scientific tool. |
| ai-coding-assistants | L1 L2 L3 | copilot, cursor, jev | HN's own profession is being changed in real time. |
| local-first-data | L1 L2 | crdt | Local-first is HN's favorite architectural bet that may finally be arriving. |
| retrieval-injection | L1 L2 | rag, prompt-injection | These two terms are the optimistic and pessimistic sides of the same LLM architecture. |
| web-platform | L2 L3 | webassembly, webgpu, webrtc | HN tracks what browsers can do and complains when they can't. |
| api-protocols | L2 L3 | graphql, grpc, protobuf | Interface design arguments recur in every architecture thread. |
| oss-sustainability | L2 L3 | open-source | HN alternates between celebrating and mourning the economics of open source. |
| remote-work-culture | L1 L3 | remote-work | Remote-work sentiment in the dataset shows a clear boom and partial normalization. |
| language-shootouts | L1 L3 | go, rust, python, ruby, javascript | Language comparisons are HN's most reliable recurring argument. |
| lisp-family | L2 L3 | common-lisp, scheme, racket, clojure | Lisp threads recur because HN has a large nostalgic and a smaller active population. |
| functional-programming | L2 L3 | haskell, clojure, elixir, erlang | FP is a long-running HN identity marker, even as the specific favorite changes. |
| mobile-development | L2 L3 | swift, kotlin, flutter, react-native | Mobile tooling debates mix platform control with cross-platform promises. |
| php-legacy | L3 | php | HN's PHP opinions have softened over time even as its share declined. |
| perl-decline | L3 | perl | The dataset shows one of the clearest long-term attention declines of a major language. |
| data-science-workflows | L2 L3 | julia | HN's data-science consensus moved from notebooks toward local query engines. |
| browser-engine-diversity | L2 L3 | mozilla | HN returns to the question of whether one browser engine will dominate the web. |
| networking-debugging | L2 | wireguard, openssh, nginx | Practical network stories are among HN's most consistently useful posts. |
| crypto-libraries | L2 L3 | openssl, letsencrypt, wireguard | Every crypto incident turns into a thread about complexity and defaults. |
| js-runtimes | L1 L2 | nodejs, deno, bun | Runtime choice is a compact way to see HN's appetite for reinvention. |
| rust-ecosystem | L1 L2 | rust | Rust's rise is one of the clearest long arcs in the dataset. |
| go-ecosystem | L1 L2 | go | A remarkable amount of HN's infrastructure stack is written in or around Go. |
| postgres-extensions | L1 L2 | postgres | HN's database optimism increasingly concentrates on Postgres and its extensions. |
| sqlite-everywhere | L1 L3 | sqlite | SQLite's humility is a recurring counterpoint to distributed-systems ambition. |
| chip-design | L1 L3 | nvidia, amd, intel, apple-silicon | Hardware threads became much more prominent as AI increased demand. |
| gpu-shortage | L1 L2 | nvidia, rtx-4090 | Scarcity changed HN's hardware conversations from benchmarks to availability.  |
| local-ai | L2 | llama, qwen, deepseek | Running models locally is HN's practical answer to API dependence. |

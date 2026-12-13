# AI Pulse: 46 AI Ledger tags checked by hand

A seeded sample (seed 20261213) of AI Ledger records, read against the comment text. It's balanced across providers: 5 "current user" tags each for OpenAI, Anthropic, Google, local models, Microsoft and DeepSeek. It adds every switch direction we'd headline (8 Anthropic → OpenAI and 4 OpenAI → Anthropic completed switches in 2026) and 4 "considering" switches.

**Auditor:** Claude Code (Opus 5.5). Two caveats: we're an Anthropic model, and Anthropic is one of the providers being measured. So the sample is balanced by construction and every row links to the comment. Gio hasn't reviewed it yet.

## Result

| Tag | Right | Borderline | Wrong |
|---|---:|---:|---:|
| Current user (30) | 20 | 3 | 7 |
| Completed switch (12) | 11 | 0 | 1 |
| Considering a switch (4) | 2 | 0 | 2 |

Current-user tags by provider (right / 5): openai 4, anthropic 2, google 2, local 5, microsoft 3, deepseek 4.

**What this means for the numbers:**
- **"Users" are overcounted.** About a quarter of current-user tags are wrong: opinions, explanations and stock talk read as use, plus two tags for a provider the comment never names (context from the thread leaking in). So the user lines on the site are *"commenters tagged as current users"*, an upper bound, not a head count. Shares between providers are less affected only if the errors are spread evenly, and 5 per provider is too few to tell.
- **Completed switches hold up:** 11 of 12, including all 8 Anthropic → OpenAI switches in 2026, which was the most surprising flow. We publish switch flows with more confidence than user counts.
- **"Considering" is weak:** 2 of 4. Advice to others and plain praise were read as the writer considering a move. The intent → action rate (60%) rests on these tags, so we treat it as indicative only.

## All 46

| # | Kind | Comment | Tags | Verdict | Note |
|---:|---|---|---|---|---|
| 1 | current:openai | [2023-07](https://news.ycombinator.com/item?id=36622077) | `openai:current:-1` | ok | Measures GPT-4 API latency through the day, so it's implied use. |
| 2 | current:openai | [2024-08](https://news.ycombinator.com/item?id=41345149) | `anthropic:current:+1 openai:current:+1` | ok | "I pay for both Claude and ChatGPT." |
| 3 | current:openai | [2024-06](https://news.ycombinator.com/item?id=40784802) | `openai/chatgpt:current:+0` | ok | Advises using ChatGPT for directions, not code. Implied use; sentiment could be -1. |
| 4 | current:openai | [2022-11](https://news.ycombinator.com/item?id=33544004) | `openai/whisper:current:+1 microsoft:unknown:+1` | wrong | Whisper run locally via whisper.cpp counted as OpenAI use. Copilot, which they do use, tagged unknown. |
| 5 | current:openai | [2023-10](https://news.ycombinator.com/item?id=37876290) | `openai/gpt-4:current:+2` | ok | "I use GPT4 for questions." |
| 6 | current:anthropic | [2026-10](https://news.ycombinator.com/item?id=50206693) | `anthropic:current:-2 (+4 others)` | borderline | "Every model or tool vendor I have interacted with is completely clueless." Use is implied at best. |
| 7 | current:anthropic | [2026-04](https://news.ycombinator.com/item?id=47706945) | `anthropic:current:+0` | ok | Talks about their subscription value shrinking. Implied use; sentiment could be -1. |
| 8 | current:anthropic | [2026-11](https://news.ycombinator.com/item?id=50384201) | `anthropic/opus-4.5:current:+1 anthropic/opus-5.5:current:+2` | wrong | Commentary on a report about AI acceleration. No personal use stated. |
| 9 | current:anthropic | [2026-02](https://news.ycombinator.com/item?id=47110769) | `anthropic:current:+1` | ok | Built a search tool for their own Claude Code history. |
| 10 | current:anthropic | [2026-06](https://news.ycombinator.com/item?id=48488458) | `anthropic:current:-1` | wrong | The comment is one line and doesn't mention Anthropic. The tag must have come from thread context. |
| 11 | current:google | [2025-11](https://news.ycombinator.com/item?id=45800557) | `amazon:current:+1 google:current:+1` | wrong | Stock-picking talk about Amazon and Alphabet, not product use. |
| 12 | current:google | [2025-04](https://news.ycombinator.com/item?id=43741124) | `google/gemini-2.5-pro:current:+2` | ok | "Gemini 2.5 pro is my choice." |
| 13 | current:google | [2026-05](https://news.ycombinator.com/item?id=48030795) | `google:current:+1 anthropic/claude-code:current:+2 openai/codex:current:+1` | ok | Compares Gemini, Claude Code and Codex from use. |
| 14 | current:google | [2026-02](https://news.ycombinator.com/item?id=47042281) | `anthropic:current:+2 google:current:-1` | wrong | Google isn't mentioned; the Anthropic tag is fine. |
| 15 | current:google | [2025-10](https://news.ycombinator.com/item?id=45709390) | `google:current:-1` | borderline | Unwanted AI answers in Google Search. That's exposure, not chosen use. |
| 16 | current:local | [2026-08](https://news.ycombinator.com/item?id=49301393) | `local/llama.cpp:current:+1` | ok | Walks through their llama-server setup. |
| 17 | current:local | [2026-01](https://news.ycombinator.com/item?id=46467167) | `local:current:+1` | ok | "I've been using koboldcpp since I first tried LLMs." |
| 18 | current:local | [2023-05](https://news.ycombinator.com/item?id=35940636) | `local/llama.cpp:current:+1` | ok | Step-by-step instructions from running it. |
| 19 | current:local | [2026-04](https://news.ycombinator.com/item?id=47824329) | `local:current:+1` | ok | "Been running a Strix Halo box since mid-2025." |
| 20 | current:local | [2026-07](https://news.ycombinator.com/item?id=48755857) | `local:current:+1` | ok | "I've had a reasonable experience with Zed and local models." |
| 21 | current:microsoft | [2023-03](https://news.ycombinator.com/item?id=35162542) | `microsoft/copilot:current:-1` | ok | "You use it every time you press tab." Uses it; sentiment mixed. |
| 22 | current:microsoft | [2024-04](https://news.ycombinator.com/item?id=40114375) | `microsoft:current:+1` | borderline | Azure Document Intelligence: a Microsoft AI service, but not an assistant or LLM. |
| 23 | current:microsoft | [2026-03](https://news.ycombinator.com/item?id=47288671) | `microsoft:current:+1 anthropic:current:+1 openai:current:+1` | ok | Praises Copilot, Claude Code and Codex IDE integrations from use. |
| 24 | current:microsoft | [2026-06](https://news.ycombinator.com/item?id=48688749) | `deepseek:current:+1 microsoft/copilot:current:-1 sw:microsoft>deepseek:completed` | ok | Copilot at work, switched to DeepSeek for personal projects. |
| 25 | current:microsoft | [2026-03](https://news.ycombinator.com/item?id=47552138) | `microsoft/copilot:current:+0` | wrong | Explains who makes Copilot. No use stated. |
| 26 | current:deepseek | [2026-10](https://news.ycombinator.com/item?id=50012236) | `deepseek:current:+2 openai/chatgpt:current:-1 openai/gpt-6.1-sol:current:+1` | ok | Pays for both and compares value. |
| 27 | current:deepseek | [2026-07](https://news.ycombinator.com/item?id=48968776) | `deepseek/deepseek-v4-pro:current:+1` | ok | "My 2 weeks with DeepSeek V4." |
| 28 | current:deepseek | [2025-01](https://news.ycombinator.com/item?id=42834680) | `deepseek:current:+0` | ok | Posted a reasoning model's output and comments on it. Implied use. |
| 29 | current:deepseek | [2026-11](https://news.ycombinator.com/item?id=50610264) | `glm/deepseek/qwen:current:-1` | ok | "It's becoming really hard using chinese models." |
| 30 | current:deepseek | [2026-05](https://news.ycombinator.com/item?id=48049322) | `deepseek:current:+0` | wrong | About model loyalty in general. No DeepSeek use stated. |
| 31 | switch a>o 2026 | [2026-06](https://news.ycombinator.com/item?id=48614456) | `sw:anthropic>openai:completed` | ok | "Have moved to it from claude code." |
| 32 | switch a>o 2026 | [2026-09](https://news.ycombinator.com/item?id=49678579) | `sw:anthropic>openai:completed` | ok | "I switched away from Anthropic to OpenAI roughly a month ago." |
| 33 | switch a>o 2026 | [2026-04](https://news.ycombinator.com/item?id=47795447) | `sw:anthropic>openai:completed` | ok | "I switched to Codex 5.4… as good as the old Claude." |
| 34 | switch a>o 2026 | [2026-01](https://news.ycombinator.com/item?id=46718024) | `sw:anthropic>openai:completed` | ok | Evaluated both and picked Codex. A choice more than a move; anthropic:current conflicts. |
| 35 | switch a>o 2026 | [2026-08](https://news.ycombinator.com/item?id=49430674) | `sw:anthropic>openai:completed` | ok | "Not looking back to Anthropic. They lost me." |
| 36 | switch a>o 2026 | [2026-04](https://news.ycombinator.com/item?id=47595234) | `sw:anthropic>openai:completed` | ok | "I switched to Codex out of frustration with Claude Code." |
| 37 | switch a>o 2026 | [2026-02](https://news.ycombinator.com/item?id=47073387) | `sw:anthropic>openai:completed` | ok | "I dropped the subscription for codex." |
| 38 | switch a>o 2026 | [2026-05](https://news.ycombinator.com/item?id=48142479) | `sw:anthropic>openai:completed` | ok | "I stopped using my Claude subscription… Back to ChatGPT and Codex." |
| 39 | switch o>a 2026 | [2026-10](https://news.ycombinator.com/item?id=50247756) | `sw:openai>anthropic:completed sw:anthropic>google:considering` | ok | "I already stopped paying ChatGPT last Nov when Claude got good", and is weighing Google. |
| 40 | switch o>a 2026 | [2026-09](https://news.ycombinator.com/item?id=49900288) | `sw:openai>anthropic:completed` | ok | "Switched back to Claude and the experience is so much better." |
| 41 | switch o>a 2026 | [2026-12](https://news.ycombinator.com/item?id=50755311) | `sw:openai>anthropic:completed` | ok | "Since I moved to Claude due to Opus 5.5 performance." |
| 42 | switch o>a 2026 | [2026-05](https://news.ycombinator.com/item?id=48169981) | `sw:openai>anthropic:completed` | wrong | Company rolled out Codex; personally uses Claude Code. Both in use, no switch stated. |
| 43 | considering | [2026-09](https://news.ycombinator.com/item?id=49656719) | `sw:anthropic>local:considering` | ok | "If they make me ID for it I'll simply cancel and use an open model." |
| 44 | considering | [2025-08](https://news.ycombinator.com/item?id=44770232) | `sw:anthropic>google:considering` | wrong | Advice to someone else (recommending), not the writer considering a move. |
| 45 | considering | [2025-04](https://news.ycombinator.com/item?id=43849119) | `sw:openai>google:considering` | ok | "I considered quitting OpenAI and using Gemini." |
| 46 | considering | [2024-05](https://news.ycombinator.com/item?id=40372159) | `sw:openai>google:considering` | wrong | Praises Gemini 1.5 over GPT-4; no move is considered. |

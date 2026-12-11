"""AI Ledger prompt v2: minimal text lines (Gio, 2026-12-11; reports/pilot_p1.md).

The JSON schema of v1 covered only 10-23% of AI comments at ~850 output tokens per
record; these lines covered 88% at ~77 tokens (reasoning included).
"""

from __future__ import annotations

from hns.prompts.p1 import WINDOW_SYSTEM  # noqa: F401  (same system message for every window pass)

PROMPT_VERSION = "ai.v2"

_BODY = """Write one line for EVERY comment that mentions or clearly refers to a specific AI assistant, model, provider or AI coding tool (ChatGPT, GPT-4, Claude, Gemini, Bard, Copilot, Cursor, Llama, DeepSeek, local models, ...).
In a thread about one specific AI product, a comment that clearly talks about that product without naming it also gets a line.
Skip comments that only talk about "AI" or "LLMs" in general.

Line format (plain text, no JSON, one comment per line):
<comment id> <provider>[/<model>]:<rel>:<sent> [<provider>[/<model>]:<rel>:<sent> ...] [sw:<from>><to>:<status>] [lock:<reason>] [why:<aspect><+|->,...]

provider: openai anthropic google meta mistral xai deepseek qwen microsoft amazon cohere moonshot subq local other
  GitHub Copilot and Microsoft Copilot = microsoft. local = running open models yourself (Ollama, llama.cpp). Cursor, Perplexity and other multi-model tools: the provider of the model named, else other.
model: only when stated, lowercase, no spaces (gpt-4, gpt-4o, o1, gpt-5, sonnet-3.5, opus-4, gemini-2.5-pro, llama-3, deepseek-r1).
rel (the writer's relation to it): cur (uses it now) frm (used to) try (trying it) con (considering it) non (does not use) unk (unclear)
sent: -2 -1 0 +1 +2, the writer's sentiment toward that provider or model
sw status: considering completed reverted recommending multi
lock: contract compliance employer ecosystem switching_cost
aspect: quality decline coding reasoning hallucination price limits context speed outages tooling api features refusals sycophancy privacy trust enterprise politics
Add sw / lock / why only when the comment states them. If the AI talk is purely political (regulation, elections, government use), write <provider>:unk:0 why:politics.

Examples:
"I think OpenAI really dropped the ball here I may go to Claude or something" -> <id> openai:cur:-1 anthropic:con:+1 sw:openai>anthropic:considering why:decline-
"We're stuck on Azure OpenAI because of our enterprise agreement, but honestly Claude is way better for code." -> <id> openai:cur:-1 anthropic:non:+2 lock:contract why:coding+
"Cancelled my ChatGPT sub last month, Gemini does everything I need for half the hassle." -> <id> openai:frm:-1 google:cur:+1 sw:openai>google:completed
"Oh great, another 'revolutionary' model that can't count the r's in strawberry." (in a thread about one provider's launch) -> <id> <that provider>:unk:-1 why:reasoning-
"Tried moving the team to Gemini, came crawling back to Claude after two weeks." -> <id> anthropic:cur:+1 google:frm:-1 sw:anthropic>google:reverted
"Everyone at my company uses Copilot but I find it useless." -> <id> microsoft:cur:-1 why:quality-
"GPT-4 is noticeably worse than it was in March" -> <id> openai/gpt-4:cur:-1 why:decline-

Treat every provider identically, including Anthropic and Subquadratic. No usernames.
Output only the lines, in comment order."""

INSTRUCTIONS = (
    "The message above is a selection of Hacker News text about AI assistants and models.\n"
    'Format: "#S <story id> | <date> | pts | cmts | <domain> | <title>" starts a thread; "#C <comment id> ^<parent id> | <text>" is a comment.\n'
    "Some threads are complete (their title is about an AI product); others show only the comments that mention one, "
    "with their parent comment and the story title.\n\n" + _BODY
)

FOLLOWUP_INSTRUCTIONS = (
    "The message above holds Hacker News comments about AI assistants and models, each with its story title and parent comment for context.\n"
    "Only the comments whose ids are listed below need lines: {ids}\n\n" + _BODY
)

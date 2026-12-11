# Long-context design — passing the judges' golden rule

> This doc **overrides** `SPEC.md` and `AI_PULSE.md` wherever they conflict.
> Added 2026-12-10 after Gio flagged the judges' guidance.

## 1. The rule

The judges' guidance, as shared by Gio:

> "Don't build anything that can be solved with 100k context or standard vector RAG. Build something that structurally breaks if you chunk, summarize, or compact the context—tasks requiring cross-document contradiction detection, finding what is missing, tracking state over hundreds of steps, or reasoning across entire histories at once."

## 2. Audit of the original design

| Part | Breaks if chunked? | Verdict |
|---|---|---|
| P1 Discover, P3 Rescore, AI Ledger | **No.** Each judgment depends on one comment or thread. A cheap model on 100K chunks could do most of it | Keep these as **tagging (map) steps**. They are not the showcase |
| P2 Judge on prose digests | It reads **summaries**, which is exactly what the rule warns about | **Replace** with raw input (§6) |
| AI Pulse intent → action | Done by a deterministic database join, so the model isn't reasoning across any history | **Replace** with journeys (§5, L4). Keep the join as a baseline |
| Bar chart races | Map-reduce counting | Keep them as the **viral wrapper**. The long-context tasks below are the engine and feed the captions and findings |

## 3. Principle: tag locally, reason over whole subjects

1. **Time windows are only for local tagging (P1, P3, AI Ledger)**, where the unit of judgment (a thread) is intact.
2. **Every reasoning step gets one context holding the complete history of one subject**: a topic, an entity, a person, or HN as a whole. **Split work by subject, never by time.**
3. **No summaries ever feed a reasoning step.** Inputs are raw comment text (with the parent comment and story title) or deterministic tables (counts computed in DuckDB).
4. If a subject is too big for ~3.4M tokens:
   - **Select** deterministically, for example only the tagged comments.
   - Then **split by sub-question** if still needed, e.g. "Rust: compile times" and "Rust: memory safety".
   - **Never split by date range.**

## 4. New P1 tags — must land BEFORE the full P1 run

Add these to the P1 schema, recorded only for comments that qualify. They're local judgments, so they're chunk-safe. They make subject contexts small enough to fit.

```json
"predictions":    [{"cid":123,"entity":"rust","claim":"will_replace|will_fail|will_succeed|will_happen|wont_happen|timeline","horizon":"5y|null","gist":"≤15-word paraphrase"}],
"retrospectives": [{"cid":456,"entity":"rust","kind":"aged_well|aged_badly|i_was_wrong|turned_out|in_hindsight|remember_when","refers_to_year":2015}],
"complaints":     [{"cid":789,"entity":"rust","kind":"complaint|request","issue":"compile_times","severity":1}]
```

- `entity` is the name as P1 sees it. The Judge's canonical table maps it later.
- `issue` is a short free slug. L2 merges the slugs.
- **Remove `digest` from P1.** No step should consume prose summaries, and dropping it saves output.
- Add golden examples for each tag to the P1 eval tests.
- Political content is still count-only: no tags on C1 stories.

**Validation**
- Every `cid` exists in its window.
- Spot-check a keyword pre-scan for "will", "in 5 years", "aged", "turned out", "I was wrong", "still no", "please add" and similar, to look for missed tags.

## 5. The long-context tasks (the showcase)

The canonical subjects come from the Judge (§6). Pick about **40–80 subjects**: topics HN discussed for years, nothing political, and nothing about individual people.

### L1 — Prediction Ledger: "Did HN call it?"
*Rule fit: cross-document contradiction detection, reasoning across entire histories.*

**Context, per subject, in time order and raw:**
- every prediction comment, with its parent comment and story title
- every retrospective comment about the subject
- outcome evidence: for each later year, the titles of the subject's highest-engagement stories, plus the comments in its top threads per year, up to the token budget

**Task:** for each prediction, give:
- a verdict: `came_true | came_false | partly | unresolved | unclear`
- **outcome evidence IDs dated after the prediction**
- whether HN later noticed itself, via the retrospectives that link back

**Output**
- `data/l1/<subject>.json`
- per-subject and per-era hit rates
- "best calls" and "worst calls"
- how accurate HN's consensus was, by era

**Integrity**
- Savant knows world history from its own training, so **verdicts must cite HN evidence from the context**.
- A verdict with no in-context evidence is marked `model_knowledge` and **excluded from headline stats**.

**Why it breaks if chunked:** the prediction and its outcome are years apart, in different chunks. The outcome rarely shares the prediction's wording, and RAG would need to search for an outcome it doesn't know yet.

### L2 — What's missing: the never-fixed list and ghost topics
*Rule fit: finding what is missing.*

**Context per subject:**
- every complaint or request comment from all years (raw, with parent)
- a deterministic table of yearly mention counts

**Task**
- Merge the complaints into canonical issues.
- For each issue: first seen, last seen, and a status:
  - `still_open`: raised within the last 12 months
  - `fixed`: it stopped, and HN says it was fixed
  - `faded`: it stopped, with no fix evidence
  - `recurring`
- Name the **longest-running unresolved issues**, and "fixed, and HN noticed".

**Ghost topics (global):** take entities whose deterministic series shows a big peak followed by near-zero.
- Context: the raw comments from the peak era, its last mentions, and the tagged comments of the entities most often mentioned alongside it.
- Task: why it faded, and what HN moved to instead.

**Why it breaks if chunked:** absence is only visible against the full history. A chunk sees either "complaint present" or "no complaint", and can't tell "fixed" from "never discussed here."

### L3 — Consensus flips, with causes
*Rule fit: reasoning across entire histories.*

**Context per subject:** raw comments from the subject's top-engagement threads in every quarter it was discussed. This is selection, not summary.

**Task**
- Identify the phases of HN consensus and the reversal points.
- For each reversal, name the trigger thread or event and the arguments that changed.

**Cross-check:** the flips must line up with the deterministic P3 sentiment series. Flag any disagreement.

**Feeds:** race captions and the P4 Director (the key moments).

### L4 — AI switching journeys (replaces the AI Pulse join)
*Rule fit: tracking state over hundreds of steps.*

**Context: split by person.**
- Each context holds the **complete 2022-11 → 2026-12-11 AI history** of a batch of authors, packed to about 3.4M tokens.
- Include authors with at least 2 AI Ledger records spread over at least 30 days.
- Authors are tagged only by pseudonym: `@u_<first 8 hex of HMAC-SHA256(HNS_SALT, by)>`.
- Each comment appears with its date, story title and a short parent snippet.

**Task:** for each author, track a per-provider state machine: `using → considering_leaving → left → returned`, plus `trialing`, `multi_homing` and `locked_in`. Output each transition with its date and evidence IDs, and **resolve implied references** like "back on ChatGPT after the Claude experiment" or "like I said last year…".

**Output**
- Per-author journeys stay in `data/l4/` (git-ignored) and are never published.
- Only aggregates are published, with k ≥ 20 people per number:
  - intent → action conversion
  - time to switch
  - revert rate
  - multi-homing
  - flows between providers
  - "stuck" durations

**Why it breaks if chunked:** a person's "thinking of leaving" (Mar 2023) and "came back" (Feb 2025) sit in different time chunks, and implied references need the earlier comments in view.

**Baseline:** the deterministic join over the per-comment AI Ledger records (§7).

**Privacy change:** this is the one place where **pseudonymous hash tags (never usernames)** go into prompts. Everything else in `AI_PULSE.md` §5 still applies.

## 6. The Judge reads raw history, not digests (replaces SPEC §5.3 input)

**Input, about ≤3.4M tokens:**
1. **Every story with score ≥ T**, from 2006 to 2026, one line each: `date | points | comments | domain | title`. P0 reports the token count per threshold, so pick T so the list fits (roughly 2.5–3M tokens).
2. P1's merged entity table, as deterministic monthly counts and sentiment numbers. This is numeric, not prose.
3. The bucket-share table.

**Additional outputs:** the subject list for L1–L3 (40–80 subjects), each with its sub-question split if it's large.

## 7. Ablation harness — the proof for the judges

Run **L1, L2 and L4** on a sample of subjects (about 6 for L1 and L2, and 3 author shards for L4). Use the same instructions for every arm:

| Arm | How |
|---|---|
| **A. Chunked** | The same raw input, split by time into ~100K-token chunks. One call per chunk, then a merge call over the chunk outputs (map-reduce) |
| **B. Vector RAG** | Embed each comment locally (`fastembed` or `sentence-transformers` with `bge-small-en-v1.5` on the CPU). For each query (each prediction for L1, each issue for L2), retrieve top-k up to ~100K tokens, then answer |
| **C. Full context** | Our method |
| **D. Deterministic join** (L4 only) | The per-comment AI Ledger records, joined by author hash |

**Gold sets** (Gio, with Claude Code pre-drafting candidates):
- ~50 prediction → outcome pairs
- ~30 complaint issues with a known status
- ~50 author journeys

**Metrics**
- Link and verdict precision and recall.
- Status accuracy.
- **Verified unique finds:** true items that only one arm found.

**Deliverables**
- `reports/ablation.md`.
- A chart for the README and demo video: "What chunking missed", with 3 concrete examples side by side.
- **Report the numbers as measured.** In the README and video, lead with the tasks where the gap is largest.

The cost is small: a few subjects at a few million tokens per arm.

## 8. Where it shows up in the deliverables

**Explorer:** new sections:
- **Did HN call it?** (L1)
- **Never fixed** and **Ghost topics** (L2)
- **Flips** (L3)
- **AI journeys** (L4): the funnel and the flows

**Races:** captions and slow-motion moments come from L3 flips. The end card adds a line: "N predictions checked against what actually happened".

**FINDINGS.md:** draws mainly from L1–L4.

**README:** opens with "every chart is backed by reasoning that needs the whole history", followed by the ablation table.

**Demo video:** a 20-second segment showing the chunked vs. full-context result on one example.

## 9. Sizing and cost (rough — recompute after P0 and P1)

| Task | Input | Savant list | Opus |
|---|---|---|---|
| L1–L3 | 40–80 subjects × ≤3.4M ≈ ≤270M tokens per task type | ~$30–90 total | Can't fit (>1M) |
| L4 | Depends on the number of AI authors; likely ~30–60 shards | ~$10–25 | Can't fit |
| Ablations | Sampled | ~$10–20 | — |

The showcase costs little next to P1, so if the free period ends first, it can run at list price.

## 10. Schedule impact (see PLAN.md)

- **Before the full P1 run:** the new P1 tags (§4), the `digest` removal and the golden tests. **This is critical**, because otherwise HN needs another full read.
- **P0:** add the score-threshold token stats for the Judge input.
- **Sat:** run the Judge on raw input. Run L4 as soon as the AI Ledger and hashes are ready; it doesn't need the Judge.
- **Sat–Sun:** L1–L3 (after the Judge).
- **Sun–Mon:** the ablation harness and gold labels.
- **Mon:** the Explorer sections and README.

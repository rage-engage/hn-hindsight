"""AI Ledger input: deterministic selection of AI-related text from the rendered threads.

Gio approved (2026-12-11) reading selected text instead of whole cached windows:
- a thread whose story title names an AI assistant, model, provider or coding tool is kept whole;
- in every other thread, each comment that names one is kept with its parent comment and
  the story header line.
The selection is packed into its own windows (same `#S` / `#C` format, story order) under
data/windows/<name>, with the same manifest and ids files as `hns pack windows`.
"""

from __future__ import annotations

import io
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

from hns.pack import BLOCKS, WINDOWS, _months, enc

# Case-insensitive aliases. Generic "AI" / "LLM" alone is deliberately not matched (AI_PULSE §4).
_CI = [
    r"chat ?gpt", r"gpt-?[345](?:\.\d)?(?:o|-turbo|-mini|-nano|-pro)?", r"gpt-?4o", r"gpt-?oss", r"openai", r"open ai",
    r"dall-?e(?: ?[23])?", r"o1-(?:preview|mini|pro)", r"o[34]-mini", r"o3-pro",
    r"anthropic", r"claude(?! shannon)", r"claude code",
    r"gemini", r"bard", r"ai studio", r"vertex ai", r"deepmind", r"notebooklm",
    r"copilot", r"codex", r"cursor (?:ide|ai|agent|composer|tab)", r"cursor\.(?:sh|com)", r"windsurf", r"codeium",
    r"perplexity", r"llama ?[1-4](?:\.\d)?", r"llama-?[1-4]", r"llama\.cpp", r"ollama", r"code ?llama",
    r"mistral", r"mixtral", r"codestral", r"deepseek", r"qwen", r"grok ?[1-4]", r"xai", r"gemma", r"phi-[1-4]",
    r"cohere", r"midjourney", r"stable diffusion", r"aider", r"cline", r"roo code", r"devin ai", r"tabnine",
    r"codewhisperer", r"amazon q", r"aws bedrock", r"amazon bedrock", r"azure openai", r"lm studio", r"kimi",
    r"subquadratic", r"subq",
]
# Case-sensitive: capitalized product names that are ordinary words in lower case.
_CS = [r"Cursor", r"Grok", r"Llama", r"Sonnet", r"Opus", r"Haiku", r"Devin", r"Zed AI"]
AI_RE = re.compile(r"\b(?:" + "|".join(_CI) + r")\b", re.I)
AI_CS_RE = re.compile(r"\b(?:" + "|".join(_CS) + r")\b")


def mentions_ai(text: str) -> bool:
    return bool(AI_RE.search(text) or AI_CS_RE.search(text))


_ITEM = re.compile(r"^#([SC]) (\d+)(?: \^(\d+))? \|", re.M)


def _items(block: str) -> list[tuple[str, int, int | None, str]]:
    """Split a rendered thread into (kind, id, parent, text-with-header)."""
    ms = list(_ITEM.finditer(block))
    out = []
    for k, m in enumerate(ms):
        end = ms[k + 1].start() if k + 1 < len(ms) else len(block)
        out.append((m.group(1), int(m.group(2)), int(m.group(3)) if m.group(3) else None, block[m.start():end].rstrip("\n")))
    return out


def select_thread(block: str) -> tuple[str, str, int]:
    """Return (mode, selected text, n_selected_comments); mode is 'full', 'comments' or ''."""
    items = _items(block)
    if not items or items[0][0] != "S":
        return "", "", 0
    head = items[0][3]
    title_line = head.split("\n", 1)[0]
    if mentions_ai(title_line.split(" | ", 5)[-1]):
        return "full", block, sum(1 for it in items if it[0] == "C")
    by_id = {it[1]: it for it in items}
    keep: set[int] = set()
    for kind, i, parent, text in items[1:]:
        if kind == "C" and mentions_ai(text.split(" | ", 1)[-1]):
            keep.add(i)
            if parent in by_id and by_id[parent][0] == "C":
                keep.add(parent)
    if not keep:
        return "", "", 0
    lines = [title_line] + [it[3] for it in items[1:] if it[1] in keep]  # tree order preserved
    return "comments", "\n".join(lines), len(keep)


def split_full(text: str, max_chars: int) -> list[tuple[str, int]]:
    """Split a whole thread by top-level subtree into pieces of <= max_chars, header repeated."""
    items = _items(text)
    head, sid = items[0][3], items[0][1]
    subtrees: list[list] = []
    for it in items[1:]:
        if it[2] == sid or not subtrees:
            subtrees.append([])
        subtrees[-1].append(it)
    pieces, cur, cur_len = [], [], len(head)
    for st in subtrees:
        sl = sum(len(it[3]) + 1 for it in st)
        if cur and cur_len + sl > max_chars:
            pieces.append(cur)
            cur, cur_len = [], len(head)
        cur.extend(st)
        cur_len += sl
    if cur:
        pieces.append(cur)
    return [(head + "\n" + "\n".join(it[3] for it in p), len(p)) for p in pieces]


def month_selection(month: str, max_chars: int) -> list[dict]:
    t = pq.read_table(BLOCKS / f"{month}.parquet", columns=["root", "story_time", "text"]).to_pylist()
    out = []
    for r in t:
        mode, text, n = select_thread(r["text"])
        if not mode:
            continue
        if mode == "full" and len(text) > max_chars:
            for piece, k in split_full(text, max_chars):
                out.append({"root": r["root"], "story_time": r["story_time"], "mode": mode, "n": k, "text": piece})
        else:
            out.append({"root": r["root"], "story_time": r["story_time"], "mode": mode, "n": n, "text": text})
    return out


def build(first: str, last: str, target: int = 150_000, name: str | None = None) -> Path:
    """Select AI text for story months [first, last] and pack it into windows of ~target tokens."""
    name = name or f"ai-sel-{target // 1000}k"
    out = WINDOWS / name
    (out / "ids").mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    rows, buf, buf_ids, buf_tok, meta_rows = [], [], [], 0, []
    stats = {"threads_full": 0, "threads_partial": 0, "comments": 0}
    e = enc()

    def flush():
        nonlocal buf, buf_ids, buf_tok
        if not buf:
            return
        wid = f"w{len(rows) + 1:04d}"
        times = [b["story_time"] for b in buf]
        n_s = len(buf)
        n_c = sum(b["n"] for b in buf)
        header = f"# Hacker News AI selection {wid} | stories {min(times):%Y-%m-%d} → {max(times):%Y-%m-%d} | {n_s} threads, {n_c} comments"
        text = header + "\n" + "\n".join(b["text"] for b in buf) + "\n"
        data = text.encode()
        (out / f"{wid}.txt.zst").write_bytes(zstandard.ZstdCompressor(level=10).compress(data))
        pq.write_table(pa.Table.from_pylist(buf_ids), out / "ids" / f"{wid}.parquet")
        import hashlib

        rows.append({
            "window_id": wid, "story_time_min": min(times), "story_time_max": max(times), "n_stories": n_s,
            "n_comments": n_c, "est_tokens": len(e.encode_ordinary(text)), "real_tokens": None,
            "sha256": hashlib.sha256(data).hexdigest(),
        })
        buf, buf_ids, buf_tok = [], [], 0

    for month in _months(first, last):
        sel = month_selection(month, max_chars=target * 4)
        sel.sort(key=lambda r: (r["story_time"], r["root"]))
        toks = [len(x) for x in e.encode_ordinary_batch([s["text"] for s in sel], num_threads=8)]
        for s, n in zip(sel, toks):
            stats["threads_full" if s["mode"] == "full" else "threads_partial"] += 1
            stats["comments"] += s["n"]
            if buf and buf_tok + n > target:
                flush()
            buf.append(s)
            buf_tok += n
            for m in _ITEM.finditer(s["text"]):
                buf_ids.append({"id": int(m.group(2)), "type": 1 if m.group(1) == "S" else 2, "time": s["story_time"], "root": s["root"]})
        print(f"{month}: {len(sel):,} threads, {sum(toks) / 1e6:.1f}M est tokens", flush=True)
    flush()
    pq.write_table(pa.Table.from_pylist(rows), out / "manifest.parquet")
    meta = {"name": name, "first": first, "last": last, "target": target, "kind": "ai_selection",
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "windows": len(rows),
            "est_tokens": sum(r["est_tokens"] for r in rows), **stats}
    (out / "pack.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=1), f"\n{time.time() - t0:.0f}s")
    return out

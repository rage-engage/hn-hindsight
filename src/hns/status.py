"""`hns status` and `hns cost`: progress per pass and ledger totals."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from hns.config import LEDGER, RUNS


def _ledger():
    if not LEDGER.exists():
        return
    with open(LEDGER) as f:
        for line in f:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def cost(since: str | None = None) -> str:
    agg: dict = defaultdict(lambda: defaultdict(float))
    for r in _ledger():
        if since and r.get("ts", "") < since:
            continue
        a = agg[r.get("pass") or "?"]
        a["attempts"] += 1
        if not r.get("ok"):
            a["errors"] += 1
            continue
        a["calls"] += 1
        for k in ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens", "list_cost", "opus_cost"):
            a[k] += r.get(k) or 0
    lines = [
        "| Pass | Calls | Errors | Input | Cached | Output | Reasoning | List $ | Opus-equiv $ |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    tot: dict = defaultdict(float)
    for p, a in sorted(agg.items()):
        lines.append(
            f"| {p} | {a['calls']:,.0f} | {a['errors']:,.0f} | {a['prompt_tokens'] / 1e6:,.1f}M | {a['cached_tokens'] / 1e6:,.1f}M | "
            f"{a['completion_tokens'] / 1e6:,.2f}M | {a['reasoning_tokens'] / 1e6:,.2f}M | ${a['list_cost']:,.2f} | ${a['opus_cost']:,.0f} |"
        )
        for k, v in a.items():
            tot[k] += v
    lines.append(
        f"| **all** | {tot['calls']:,.0f} | {tot['errors']:,.0f} | {tot['prompt_tokens'] / 1e6:,.1f}M | {tot['cached_tokens'] / 1e6:,.1f}M | "
        f"{tot['completion_tokens'] / 1e6:,.2f}M | {tot['reasoning_tokens'] / 1e6:,.2f}M | ${tot['list_cost']:,.2f} | ${tot['opus_cost']:,.0f} |"
    )
    return "\n".join(lines)


def status(minutes: int = 10) -> str:
    from hns.passes.p1_discover import manifest

    lines = []
    for pas in ("p1", "ai", "labels"):
        root = RUNS / pas
        if not root.exists():
            continue
        for d in sorted(x for x in root.iterdir() if x.is_dir()):
            pack = d.name.split("@")[0]
            try:
                total = len(manifest(pack))
            except FileNotFoundError:
                total = 0
            done = len([p for p in d.glob("*.json") if not p.name.startswith("failed")])
            failed = (d / "failed.jsonl").read_text().count("\n") if (d / "failed.jsonl").exists() else 0
            lines.append(f"{pas} {d.name}: {done:,}/{total:,} done, {failed} failure lines")
    cut = datetime.now(timezone.utc) - timedelta(minutes=minutes)

    def ended(r) -> datetime:  # ledger ts is the attempt start; count calls by when they finished
        try:
            return datetime.fromisoformat(r["ts"]) + timedelta(seconds=r.get("latency_s") or 0)
        except (KeyError, ValueError):
            return datetime.min.replace(tzinfo=timezone.utc)

    recent = [r for r in _ledger() if ended(r) >= cut]
    ok = [r for r in recent if r.get("ok")]
    errs = [r for r in recent if not r.get("ok")]
    inp = sum(r.get("prompt_tokens") or 0 for r in ok)
    out = sum(r.get("completion_tokens") or 0 for r in ok)
    lines.append(
        f"last {minutes} min: {len(ok)} calls finished, {len(errs)} errors "
        f"({', '.join(sorted({str(r.get('status')) for r in errs})) or '-'}), "
        f"{inp / minutes / 1e6:.2f}M input tok/min, {out / minutes / 1e3:.0f}K output tok/min"
    )
    return "\n".join(lines)

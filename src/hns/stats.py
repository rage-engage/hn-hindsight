"""Pack reports: reports/pack_stats.md and reports/judge_input_stats.md."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from hns.clean import clean_title, domain
from hns.config import REPORTS
from hns.pack import BLOCKS, TOKENS_PER_REAL, WINDOWS, _con, _months, _src, enc, source_files


def pack_stats(name: str) -> str:
    out = WINDOWS / name
    meta = json.loads((out / "pack.json").read_text())
    con = _con()
    m = f"read_parquet('{out / 'manifest.parquet'}')"
    per_year = con.execute(
        f"""SELECT year(story_time_min) y, count(*) w, sum(n_stories) s, sum(n_comments) c, sum(est_tokens) t
            FROM {m} GROUP BY 1 ORDER BY 1"""
    ).fetchall()
    dist = con.execute(
        f"""SELECT min(est_tokens), quantile_cont(est_tokens, 0.5), max(est_tokens),
                   min(story_time_max - story_time_min), quantile_cont(epoch(story_time_max - story_time_min), 0.5) / 86400,
                   max(story_time_max - story_time_min)
            FROM {m}"""
    ).fetchone()
    blocks = ", ".join(repr(str(BLOCKS / f"{mm}.parquet")) for mm in _months(meta["first"], meta["last"]))
    trunc = con.execute(
        f"""SELECT sum(len(regexp_extract_all(text, 'tokens elided\\]'))), count(*) FILTER (WHERE est_tokens > {meta['target']}),
                   max(est_tokens) FROM read_parquet([{blocks}])"""
    ).fetchone()

    lines = [
        f"# Pack stats: `{name}`",
        "",
        f"Built {meta['built_at'][:16]} UTC. Story months **{meta['first']} → {meta['last']}**, target **{meta['target']:,}** estimated tokens per window.",
        "",
        "Estimated tokens use tiktoken `o200k_base`. Savant bills about "
        f"{1 / TOKENS_PER_REAL:.3f}× that (`reports/api_probe.md`), shown as \"≈ Savant\".",
        "",
        "| Year | Windows | Stories | Comments | Est. tokens | ≈ Savant tokens |",
        "|---|---|---|---|---|---|",
    ]
    tw = ts = tc = tt = 0
    for y, w, s, c, t in per_year:
        lines.append(f"| {y} | {w:,} | {s:,} | {c:,} | {t / 1e6:,.0f}M | {t / TOKENS_PER_REAL / 1e6:,.0f}M |")
        tw, ts, tc, tt = tw + w, ts + s, tc + c, tt + t
    lines.append(f"| **Total** | **{tw:,}** | **{ts:,}** | **{tc:,}** | **{tt / 1e6:,.0f}M** | **{tt / TOKENS_PER_REAL / 1e6:,.0f}M** |")
    lines += [
        "",
        f"- Window size (est. tokens): min {dist[0]:,}, median {dist[1]:,.0f}, max {dist[2]:,}.",
        f"- Story-time span per window: min {dist[3]}, median {dist[4]:.1f} days, max {dist[5]}.",
        f"- Threads bigger than one window, split by top-level subtree: {trunc[1]:,} (largest thread {trunc[2]:,} est. tokens).",
        f"- Comments or story texts truncated at 1,500 tokens: {trunc[0]:,}.",
        "",
    ]
    text = "\n".join(lines)
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / "pack_stats.md"
    # One section per pack name, newest first, keeping other packs' sections.
    sections = {}
    if path.exists():
        for sec in path.read_text().split("\n# Pack stats: ")[0:]:
            sec = sec if sec.startswith("# Pack stats: ") else "# Pack stats: " + sec
            key = sec.split("`")[1] if "`" in sec else None
            if key and key != name:
                sections[key] = sec.rstrip() + "\n"
    path.write_text("\n".join([text] + list(sections.values())))
    print(text)
    return text


def judge_stats(thresholds: tuple[int, ...] = (50, 100, 200, 300, 500), ai_from: str = "2022-11") -> str:
    """Token cost of the Judge's raw story list (LONG_CONTEXT §6): `date | points | comments | domain | title`."""
    con = _con()
    rows = con.execute(
        f"""SELECT time, score, descendants, url, title FROM {_src(source_files())}
            WHERE type = 1 AND deleted = 0 AND dead = 0 AND score >= {min(thresholds)} ORDER BY time"""
    ).fetchall()
    fmt = [f"{t:%Y-%m-%d} | {s} | {d} | {domain(u) or 'self'} | {clean_title(ti)}" for t, s, d, u, ti in rows]
    ntoks = [len(x) + 1 for x in enc().encode_ordinary_batch(fmt, num_threads=8)]
    ai_cut = datetime.strptime(ai_from + "-01", "%Y-%m-%d").replace(tzinfo=timezone.utc)
    lines = [
        "# Judge input: story-list size by score threshold",
        "",
        "One line per live story: `date | points | comments | domain | title` (`docs/LONG_CONTEXT.md` §6).",
        "Estimated tokens use tiktoken o200k; ≈ Savant multiplies by "
        f"{1 / TOKENS_PER_REAL:.3f}. The Judge's budget is about 2.5–3M tokens for this list.",
        f"Data through {rows[-1][0]:%Y-%m-%d}.",
        "",
        "| Score ≥ | Stories (all years) | ≈ Savant tokens (all) | Stories (≥ " + ai_from + ") | ≈ Savant tokens (≥ " + ai_from + ") |",
        "|---|---|---|---|---|",
    ]
    for th in thresholds:
        sel = [(r, n) for r, n in zip(rows, ntoks) if r[1] >= th]
        ai = [(r, n) for r, n in sel if r[0] >= ai_cut]
        lines.append(
            f"| {th} | {len(sel):,} | {sum(n for _, n in sel) / TOKENS_PER_REAL / 1e6:,.2f}M | "
            f"{len(ai):,} | {sum(n for _, n in ai) / TOKENS_PER_REAL / 1e6:,.2f}M |"
        )
    text = "\n".join(lines) + "\n"
    (REPORTS / "judge_input_stats.md").write_text(text)
    print(text)
    return text

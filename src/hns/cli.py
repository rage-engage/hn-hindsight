"""`hns` command-line entry point."""

from __future__ import annotations

import typer

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command("download")
def download_cmd(workers: int = typer.Option(16, help="Parallel file downloads")) -> None:
    """Fetch the raw Parquet files (data/*, stats.csv) into data/raw."""
    from hns.download import download

    download(max_workers=workers)


@app.command("backfill")
def backfill_cmd(months: list[str] = typer.Argument(..., help="Months as YYYY-MM")) -> None:
    """Pull months missing from the HF dataset from its upstream (ClickHouse playground) into data/raw/backfill."""
    from hns.download import backfill

    backfill(months)


@app.command("hnapi")
def hnapi_cmd(
    end: int = typer.Option(None, help="Last item id (default: maxitem at first run, then remembered)"),
    concurrency: int = typer.Option(64, help="Parallel GETs"),
    consolidate_only: bool = typer.Option(False, "--consolidate-only", help="Only rebuild the monthly files"),
) -> None:
    """Backfill everything after the HF dataset (id > 49,395,220) from the official HN API."""
    from hns import hnapi

    if consolidate_only:
        hnapi.consolidate()
    else:
        hnapi.backfill(end=end, concurrency=concurrency)


@app.command("probe")
def probe_cmd(name: str = typer.Argument(..., help="basic | cache | cache_concurrent | rate")) -> None:
    """Phase 0 API probes. Results go to runs/probe/<name>.json."""
    import asyncio
    import json

    from hns.probe import PROBES

    if name not in PROBES:
        raise typer.BadParameter(f"unknown probe {name!r}; choose from {sorted(PROBES)}")
    out = asyncio.run(PROBES[name]())
    print(json.dumps(out, indent=2, ensure_ascii=False)[:6000])


pack_app = typer.Typer(no_args_is_help=True, help="P0 Pack: roots -> threads -> windows.")
app.add_typer(pack_app, name="pack")


@pack_app.command("roots")
def pack_roots() -> None:
    """Root story id of every item in the archive -> data/derived/roots.parquet."""
    from hns import pack

    pack.roots()


@pack_app.command("threads")
def pack_threads(
    first: str = typer.Option(..., "--from", help="First story month, YYYY-MM"),
    last: str = typer.Option(..., "--to", help="Last story month, YYYY-MM"),
    workers: int = typer.Option(8),
    force: bool = typer.Option(False, help="Rebuild months that already exist"),
) -> None:
    """Render every thread (story + comments, tree order, cleaned, token-counted) per story month."""
    from hns import pack

    pack.threads(first, last, workers=workers, force=force)


@pack_app.command("windows")
def pack_windows(
    first: str = typer.Option(..., "--from"),
    last: str = typer.Option(..., "--to"),
    target: int = typer.Option(..., help="Target estimated (o200k) tokens per window"),
    name: str = typer.Option(None, help="Output folder under data/windows (default: <from>_<to>_<target>k)"),
) -> None:
    """Group whole threads into windows of ~target tokens."""
    from hns import pack

    pack.windows(first, last, target, name)


@pack_app.command("stats")
def pack_stats_cmd(name: str = typer.Argument(..., help="Pack folder under data/windows")) -> None:
    """Write reports/pack_stats.md for one pack."""
    from hns.stats import pack_stats

    pack_stats(name)


@pack_app.command("judge-stats")
def judge_stats_cmd() -> None:
    """Write reports/judge_input_stats.md (Judge story-list size per score threshold)."""
    from hns.stats import judge_stats

    judge_stats()


@app.command("probe-windows")
def probe_windows_cmd(
    name: str = typer.Argument(..., help="Pack folder under data/windows"),
    wids: str = typer.Argument(..., help="Comma-separated window ids, sent concurrently"),
    effort: str = typer.Option("low"),
) -> None:
    """Calibration + throughput probe on real packed windows (small pilot)."""
    import asyncio
    import json

    from hns.probe import windows_probe

    out = asyncio.run(windows_probe(name, wids.split(","), effort))
    print(json.dumps(out, indent=2))


run_app = typer.Typer(no_args_is_help=True, help="LLM passes.")
app.add_typer(run_app, name="run")


def _select(pack: str, windows: str | None, years: str | None) -> list[str]:
    from hns.passes.p1_discover import manifest

    man = manifest(pack)
    wids = sorted(man)
    if windows:
        sel: list[str] = []
        for part in windows.split(","):
            if "-" in part:
                a, b = part.split("-")
                sel += [w for w in wids if a <= w <= b]
            else:
                sel.append(part)
        wids = [w for w in sel if w in man]
    if years:
        ys = {int(y) for y in years.split(",")}
        wids = [w for w in wids if man[w]["story_time_min"].year in ys]
    return wids


def _run_pass(passname: str, pack: str, windows, years, effort: str, concurrency: int, tag, force: bool, dry_run: bool,
              out_per_window: int) -> None:
    import asyncio
    import json
    import time
    from datetime import datetime, timezone

    from hns.client import new_http
    from hns.config import OPUS_PRICE, PRICE
    from hns.pack import TOKENS_PER_REAL
    from hns.passes import ai_ledger, labels, p1_discover
    from hns.runner import run_pool

    mod = {"p1": p1_discover, "ai": ai_ledger, "labels": labels}[passname]
    man = p1_discover.manifest(pack)
    wids = _select(pack, windows, years)
    out = mod.OUT / (pack if not tag else f"{pack}@{tag}")
    todo = [w for w in wids if force or not mod.is_done(out, w, man[w]["sha256"])]
    toks = sum(man[w]["est_tokens"] for w in todo) / TOKENS_PER_REAL
    out_toks = out_per_window * len(todo)
    print(f"{passname} {pack}{'@' + tag if tag else ''}: {len(todo)} of {len(wids)} windows to run, effort {effort}, concurrency {concurrency}")
    print(f"  input  ≈ {toks / 1e6:,.1f}M tokens, output ≈ {out_toks / 1e6:,.1f}M ({out_per_window / 1e3:.0f}K/window assumed)")
    # Output-bound (reports/pilot_p1.md): ~120 output tokens/s per call in flight.
    hours = max(toks / 2.2e6 / 60, out_toks / (concurrency * 120) / 3600)
    print(f"  time   ≈ {hours:,.1f} h (output-bound at ~120 tok/s per call x {concurrency} calls, or 2.2M input tokens/min)")
    print(f"  list   ≈ ${(toks * PRICE['input'] + out_toks * PRICE['output']) / 1e6:,.2f}   "
          f"Opus-equivalent ≈ ${(toks * OPUS_PRICE['input'] + out_toks * OPUS_PRICE['output']) / 1e6:,.0f}", flush=True)
    if dry_run or not todo:
        return

    failed_path = out / "failed.jsonl"
    t_start = time.monotonic()

    def done(wid, res, stats, lim):
        el = (time.monotonic() - t_start) / 60
        extra = res.get("summary") or (f"cov {res['cov']:.3f} ent {res['ent']} pred {res['pred']} retro {res['retro']} "
                                       f"compl {res['compl']} bad_ids {res['bad_ids']}")
        print(f"{datetime.now():%H:%M:%S} ok {res['wid']} {res['s']}s in {res['in'] / 1e3:.0f}K out {res['out'] / 1e3:.1f}K "
              f"(reason {res['reason'] / 1e3:.1f}K) {extra} | {stats['ok']}/{len(todo)} "
              f"| {lim.tokens_last_minute() / 1e6:.1f}M tok sent last min | {el:.0f} min", flush=True)

    def error(wid, e, stats):
        print(f"{datetime.now():%H:%M:%S} FAIL {wid}: {type(e).__name__}: {str(e)[:300]}", flush=True)
        out.mkdir(parents=True, exist_ok=True)
        with open(failed_path, "a") as f:
            f.write(json.dumps({"wid": wid, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "error": f"{type(e).__name__}: {str(e)[:1000]}"}) + "\n")

    async def main():
        async with new_http() as http:
            return await run_pool(
                todo,
                lambda w: mod.run_window(http, pack, w, effort=effort, man=man, label=tag, out=out),
                concurrency=concurrency,
                cost_of=lambda w: int(man[w]["est_tokens"] / TOKENS_PER_REAL),
                on_done=done,
                on_error=error,
            )

    stats = asyncio.run(main())
    print(f"done: {stats['ok']} ok, {stats['failed']} failed, {stats['wall_s'] / 60:.1f} min", flush=True)


@run_app.command("p1")
def run_p1(
    pack: str = typer.Option("ai-500k", help="Pack folder under data/windows"),
    windows: str = typer.Option(None, help="w0001,w0005 or w0001-w0100 (default: all)"),
    years: str = typer.Option(None, help="Only windows whose first story is in these years, e.g. 2023,2024"),
    effort: str = typer.Option("low", help="reasoning_effort: low | medium | high | max"),
    concurrency: int = typer.Option(9),
    tag: str = typer.Option(None, help="Write to runs/p1/<pack>@<tag> (pilots, effort comparisons)"),
    force: bool = typer.Option(False, help="Re-run windows that already have a valid output"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print the token/time/cost estimate and exit"),
) -> None:
    """P1 Discover over a pack, pipelined and resumable."""
    _run_pass("p1", pack, windows, years, effort, concurrency, tag, force, dry_run, out_per_window=25_000)


@run_app.command("ai")
def run_ai(
    pack: str = typer.Option("ai-sel-150k", help="AI-selection pack under data/windows (hns ai-select)"),
    windows: str = typer.Option(None),
    years: str = typer.Option(None),
    effort: str = typer.Option("low"),
    concurrency: int = typer.Option(9),
    tag: str = typer.Option(None),
    force: bool = typer.Option(False),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """AI Ledger over an AI-selection pack, pipelined and resumable."""
    _run_pass("ai", pack, windows, years, effort, concurrency, tag, force, dry_run, out_per_window=60_000)


@run_app.command("labels")
def run_labels(
    pack: str = typer.Option("labels-all", help="Label batch pack under data/windows (hns labels-build)"),
    windows: str = typer.Option(None),
    effort: str = typer.Option("low"),
    concurrency: int = typer.Option(3),
    tag: str = typer.Option(None),
    force: bool = typer.Option(False),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Story labels from title lines, pipelined and resumable."""
    _run_pass("labels", pack, windows, None, effort, concurrency, tag, force, dry_run, out_per_window=58_000)


@app.command("labels-build")
def labels_build_cmd(
    name: str = typer.Option("labels-all"),
    first: str = typer.Option(None, "--from"),
    last: str = typer.Option(None, "--to"),
) -> None:
    """Batches of 2,000 title lines: stories with >=10 comments plus a 2% sample of the rest."""
    from hns.passes.labels import build

    build(name, first, last)


judge_app = typer.Typer(no_args_is_help=True, help="P2 Judge on raw story history.")
app.add_typer(judge_app, name="judge")


@judge_app.command("build")
def judge_build(min_score: int = typer.Option(200)) -> None:
    """Write data/judge/stories_ge<T>.txt: every live story with score >= T, one raw line each."""
    from hns.passes.judge import build_input

    build_input(min_score)


@judge_app.command("run")
def judge_run(
    min_score: int = typer.Option(200),
    effort: str = typer.Option("high"),
    tag: str = typer.Option("v1"),
    run_id: int = typer.Option(1, help="Independent run number (keep races found in >= 2 runs)"),
    mentions: str = typer.Option(None, help="Mentions folder for the stage-A entities (default: built for this run)"),
) -> None:
    """Run the Judge: two calls (entities, then races/hypotheses/subjects) on the cached story list."""
    import asyncio

    from hns.passes.judge import run

    asyncio.run(run(min_score, effort, tag, run_id, mentions))


@app.command("items")
def items_cmd(
    first: str = typer.Option(..., "--from"),
    last: str = typer.Option(..., "--to"),
    workers: int = typer.Option(6),
    force: bool = typer.Option(False),
) -> None:
    """Explode rendered threads into one row per story/comment -> data/derived/items/<month>.parquet."""
    from hns.dossier import items

    items(first, last, workers, force)


lc_app = typer.Typer(no_args_is_help=True, help="L1-L3 long-context tasks on subject dossiers.")
app.add_typer(lc_app, name="lc")


@lc_app.command("mentions")
def lc_mentions(
    catalog: str = typer.Argument(..., help="Judge catalog JSON (runs/judge/...)"),
    first: str = typer.Option("2006-10", "--from"),
    last: str = typer.Option("2026-12", "--to"),
    workers: int = typer.Option(6),
    name: str = typer.Option(None, help="Mentions folder name (default: catalog file stem)"),
) -> None:
    """Keyword pass with the catalog's aliases -> data/derived/mentions/<name>/<month>.parquet."""
    from pathlib import Path

    from hns.dossier import mentions

    mentions(Path(catalog), first, last, workers, name)


@lc_app.command("build")
def lc_build(
    catalog: str = typer.Argument(...),
    task: str = typer.Option(..., help="L1 | L2 | L3"),
    subjects: str = typer.Option(None, help="Comma-separated subject ids (default: all subjects with this task)"),
    name: str = typer.Option(None, help="Mentions folder name (default: catalog file stem)"),
) -> None:
    """Build raw subject dossiers (deterministic selection, time order) for one task."""
    import json
    from pathlib import Path

    from hns.passes.longctx import build

    cat = json.loads(Path(catalog).read_text())
    name = name or Path(catalog).stem
    want = set(subjects.split(",")) if subjects else None
    for s in cat["subjects"]:
        if task not in s["tasks"] or (want and s["subject_id"] not in want):
            continue
        out, meta = build(Path(catalog), s, task, name)
        print(f"{task} {s['subject_id']}: {meta['est_tokens']:,} est tokens -> {out}", flush=True)


@lc_app.command("run")
def lc_run(
    catalog: str = typer.Argument(...),
    task: str = typer.Option(...),
    subjects: str = typer.Option(None),
    effort: str = typer.Option("high"),
    concurrency: int = typer.Option(3),
    inflight: float = typer.Option(3.6e6, help="Max dossier tokens in flight (other passes use the rest of the 5M)"),
    tag: str = typer.Option("v1"),
    name: str = typer.Option(None, help="Dossier/mentions folder name (default: catalog file stem)"),
    force: bool = typer.Option(False),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Run L1/L2/L3 on built dossiers: one call per subject, pipelined, resumable."""
    import asyncio
    import json
    import time
    from datetime import datetime, timezone
    from pathlib import Path

    from hns.client import new_http
    from hns.pack import TOKENS_PER_REAL
    from hns.passes.longctx import DOSSIERS, OUT, run_one
    from hns.runner import Limiter

    cat = json.loads(Path(catalog).read_text())
    name = name or Path(catalog).stem
    want = set(subjects.split(",")) if subjects else None
    subs = [s["subject_id"] for s in cat["subjects"] if task in s["tasks"] and (not want or s["subject_id"] in want)]
    meta = {s: json.loads((DOSSIERS / name / task / f"{s}.json").read_text()) for s in subs
            if (DOSSIERS / name / task / f"{s}.json").exists()}
    todo = [s for s in meta if force or not (OUT / name / task / f"{s}.json").exists()]
    todo.sort(key=lambda s: -meta[s]["est_tokens"])  # biggest first, so the tail is short
    toks = sum(meta[s]["est_tokens"] for s in todo) / TOKENS_PER_REAL
    print(f"{task} {name}: {len(todo)} of {len(subs)} subjects to run ({len(subs) - len(meta)} without a dossier), "
          f"≈{toks / 1e6:,.1f}M input tokens, ≈{len(todo) * 25_000 / 1e6:.1f}M output, concurrency {concurrency}", flush=True)
    if dry_run or not todo:
        return
    failed = OUT / name / task / "failed.jsonl"

    async def main():
        lim = Limiter(concurrency=concurrency, inflight_tokens=inflight)
        async with new_http(timeout_s=3600) as http:
            async def one(s):
                n = int(meta[s]["est_tokens"] / TOKENS_PER_REAL)
                await lim.acquire(n)
                try:
                    res = await run_one(http, name, task, s, effort, tag)
                    print(f"{datetime.now():%H:%M:%S} " + json.dumps(res), flush=True)
                except Exception as e:
                    print(f"{datetime.now():%H:%M:%S} FAIL {s}: {type(e).__name__}: {str(e)[:300]}", flush=True)
                    failed.parent.mkdir(parents=True, exist_ok=True)
                    with open(failed, "a") as f:
                        f.write(json.dumps({"subject": s, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                            "error": f"{type(e).__name__}: {str(e)[:1000]}"}) + "\n")
                finally:
                    await lim.release(n)
            t0 = time.monotonic()
            await asyncio.gather(*(one(s) for s in todo))
            print(f"done {task}: {len(todo)} subjects in {(time.monotonic() - t0) / 60:.0f} min", flush=True)

    asyncio.run(main())


@lc_app.command("report")
def lc_report(
    catalog: str = typer.Argument(...),
    task: str = typer.Option("L1", help="L1 (others to come)"),
    name: str = typer.Option(None, help="Run folder name (default: catalog file stem)"),
    min_days: int = typer.Option(90, help="Outcome evidence must be at least this many days after the prediction"),
) -> None:
    """Aggregate a task's outputs with the timestamp integrity rules -> reports/ (no model call)."""
    import json
    from pathlib import Path

    from hns.l1_report import aggregate

    if task != "L1":
        raise typer.BadParameter("only L1 for now")
    print(json.dumps(aggregate(Path(catalog), name or Path(catalog).stem, min_days), indent=1))


@app.command("site")
def site_cmd(
    catalog: str = typer.Argument("runs/judge/v1_curated.json"),
    name: str = typer.Option("v1_ge200_run1"),
) -> None:
    """Write the results site's data (site/data/*.json) and site/index.html. No model call."""
    import json
    from pathlib import Path

    from hns.site import build

    print(json.dumps(build(Path(catalog), name), indent=1))


abl_app = typer.Typer(no_args_is_help=True, help="L1 ablation: chunked (A) and RAG (B) vs full context (C).")
app.add_typer(abl_app, name="ablation")

ABL_SUBJECTS = "vcs-migrations,cloud-hosting-costs,sqlite-everywhere,open-weight-models"


@abl_app.command("run")
def ablation_run(
    name: str = typer.Option("v1_ge200_run1"),
    subjects: str = typer.Option(ABL_SUBJECTS),
    arms: str = typer.Option("A,B"),
    effort: str = typer.Option("high"),
    concurrency: int = typer.Option(1),
    inflight: float = typer.Option(1.0e6),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Run arms A (chunked map-reduce) and B (vector RAG) of the L1 ablation. Resumable."""
    import asyncio
    import json
    import time
    from datetime import datetime

    from hns.ablation import plan, rag_batches, run_chunked, run_rag
    from hns.client import new_http
    from hns.runner import Limiter

    subs = subjects.split(",")
    want = set(arms.split(","))
    p = plan(name, subs)
    a = sum(v["A_calls"] for v in p.values()) if "A" in want else 0
    b = sum(v["B_calls"] for v in p.values()) if "B" in want else 0
    dd = sum(v["D_calls"] for v in p.values()) * len(want & {"D", "E"})
    est_in = (sum(v["est_tokens"] for v in p.values()) * 1.05 if "A" in want else 0) + (b + dd) * 95_000
    print(f"ablation {name}: {len(subs)} subjects, arm A ≈{a} calls, arm B ≤{b} calls, arm D ≤{dd} calls, "
          f"≈{est_in / 1e6:.1f}M input, ≈${est_in / 1e6 * 0.10 + (a + b + dd) * 12_000 / 1e6 * 0.50:.2f} list", flush=True)
    print(json.dumps(p), flush=True)
    if dry_run:
        return
    prepared = {}
    from hns.ablation import RAG_ARMS

    for arm, (src, _) in RAG_ARMS.items():
        if arm not in want:
            continue
        for s in subs:
            t0 = time.monotonic()
            prepared[arm, s] = rag_batches(name, s, src)
            print(f"{datetime.now():%H:%M:%S} retrieval ready {arm} {s}: {len(prepared[arm, s][1])} calls "
                  f"({time.monotonic() - t0:.0f} s)", flush=True)

    async def main():
        lim = Limiter(concurrency=concurrency, inflight_tokens=inflight)
        async with new_http(timeout_s=3600) as http:
            async def go(arm, s):
                t0 = time.monotonic()
                try:
                    if arm == "A":
                        r = await run_chunked(http, lim, name, s, effort)
                    else:
                        r = await run_rag(http, lim, name, s, prepared[arm, s], effort, arm)
                    print(f"{datetime.now():%H:%M:%S} done {arm} {s}: {len(r['rows'])} rows "
                          f"({(time.monotonic() - t0) / 60:.0f} min)", flush=True)
                except Exception as e:
                    print(f"{datetime.now():%H:%M:%S} FAIL {arm} {s}: {type(e).__name__}: {str(e)[:300]}", flush=True)
            await asyncio.gather(*(go(arm, s) for s in subs for arm in ("A", "B", "D", "E") if arm in want))

    asyncio.run(main())


@abl_app.command("report")
def ablation_report(
    name: str = typer.Option("v1_ge200_run1"),
    subjects: str = typer.Option(ABL_SUBJECTS),
) -> None:
    """Score the finished arms against each other -> reports/ablation.md. No model call."""
    import json

    from hns.ablation import score

    print(json.dumps(score(name, subjects.split(",")), indent=1))


@abl_app.command("l2-run")
def ablation_l2_run(
    name: str = typer.Option("v1_ge200_run1"),
    subjects: str = typer.Option("cloud-hosting-costs,vcs-migrations,web-servers,single-board-computers"),
    arms: str = typer.Option("A,B"),
    effort: str = typer.Option("high"),
    concurrency: int = typer.Option(1),
    inflight: float = typer.Option(1.0e6),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """L2 ablation: chunked map-reduce (A) and RAG handed C's issues (B). Resumable."""
    import asyncio
    import json
    import time
    from datetime import datetime

    from hns.ablation_l2 import plan, rag_batches, run_chunked, run_rag
    from hns.client import new_http
    from hns.runner import Limiter

    subs, want = subjects.split(","), set(arms.split(","))
    p = plan(name, subs)
    a = sum(v["A_calls"] for v in p.values()) if "A" in want else 0
    b = sum(v["B_calls"] for v in p.values()) if "B" in want else 0
    est_in = (sum(v["est_tokens"] for v in p.values()) * 1.05 if "A" in want else 0) + b * 95_000
    print(f"ablation L2 {name}: {len(subs)} subjects, arm A ≈{a} calls, arm B ≈{b} calls, ≈{est_in / 1e6:.1f}M input, "
          f"≈${est_in / 1e6 * 0.10 + (a + b) * 15_000 / 1e6 * 0.50:.2f} list", flush=True)
    print(json.dumps(p), flush=True)
    if dry_run:
        return
    prepared = {}
    if "B" in want:
        for s in subs:
            t0 = time.monotonic()
            prepared[s] = rag_batches(name, s)
            print(f"{datetime.now():%H:%M:%S} retrieval ready L2 B {s}: {len(prepared[s][1])} calls "
                  f"({time.monotonic() - t0:.0f} s)", flush=True)

    async def main():
        lim = Limiter(concurrency=concurrency, inflight_tokens=inflight)
        async with new_http(timeout_s=3600) as http:
            async def go(arm, s):
                t0 = time.monotonic()
                try:
                    r = await (run_chunked(http, lim, name, s, effort) if arm == "A" else run_rag(http, lim, name, s, prepared[s], effort))
                    print(f"{datetime.now():%H:%M:%S} done L2 {arm} {s}: {len(r['rows'])} rows "
                          f"({(time.monotonic() - t0) / 60:.0f} min)", flush=True)
                except Exception as e:
                    print(f"{datetime.now():%H:%M:%S} FAIL L2 {arm} {s}: {type(e).__name__}: {str(e)[:300]}", flush=True)
            await asyncio.gather(*(go(arm, s) for s in subs for arm in ("A", "B") if arm in want))

    asyncio.run(main())


@abl_app.command("l2-report")
def ablation_l2_report(
    name: str = typer.Option("v1_ge200_run1"),
    subjects: str = typer.Option("cloud-hosting-costs,vcs-migrations,web-servers,single-board-computers"),
) -> None:
    """Score the L2 ablation arms -> reports/ablation_l2.md. No model call."""
    import json

    from hns.ablation_l2 import score

    print(json.dumps(score(name, subjects.split(",")), indent=1, default=str))


@abl_app.command("l3-run")
def ablation_l3_run(
    name: str = typer.Option("v1_ge200_run1"),
    subjects: str = typer.Option("ai-coding-assistants,cloud-hosting-costs,css-frameworks,privacy-messengers,vcs-migrations,web-servers"),
    effort: str = typer.Option("high"),
    concurrency: int = typer.Option(1),
    inflight: float = typer.Option(1.0e6),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """L3 ablation: chunked map-reduce (A3) against full context. Resumable."""
    import asyncio
    import json
    import time
    from datetime import datetime

    from hns.ablation_l3 import plan, run_chunked
    from hns.client import new_http
    from hns.runner import Limiter

    subs = subjects.split(",")
    p = plan(name, subs)
    a = sum(v["A_calls"] for v in p.values())
    est_in = sum(v["est_tokens"] for v in p.values()) * 1.05
    print(f"ablation L3 {name}: {len(subs)} subjects, arm A ≈{a} calls, ≈{est_in / 1e6:.1f}M input, "
          f"≈${est_in / 1e6 * 0.10 + a * 15_000 / 1e6 * 0.50:.2f} list", flush=True)
    print(json.dumps(p), flush=True)
    if dry_run:
        return

    async def main():
        lim = Limiter(concurrency=concurrency, inflight_tokens=inflight)
        async with new_http(timeout_s=3600) as http:
            async def go(s):
                t0 = time.monotonic()
                try:
                    r = await run_chunked(http, lim, name, s, effort)
                    print(f"{datetime.now():%H:%M:%S} done L3 A {s}: {len(r['rows'])} rows ({(time.monotonic() - t0) / 60:.0f} min)", flush=True)
                except Exception as e:
                    print(f"{datetime.now():%H:%M:%S} FAIL L3 A {s}: {type(e).__name__}: {str(e)[:300]}", flush=True)
            await asyncio.gather(*(go(s) for s in subs))

    asyncio.run(main())


@abl_app.command("l3-stress-run")
def ablation_l3_stress_run(
    name: str = typer.Option("v1_ge200_run1"),
    subjects: str = typer.Option("ai-coding-assistants,cloud-hosting-costs,css-frameworks,privacy-messengers,vcs-migrations,web-servers,"
                                 "language-shootouts,bsd-vs-linux,functional-programming,editor-wars,javascript-framework-churn,nosql-vs-sql"),
    arms: str = typer.Option("S,C2,R"),
    effort: str = typer.Option("high"),
    concurrency: int = typer.Option(5),
    inflight: float = typer.Option(3.8e6),
    tpm: float = typer.Option(4.0e6),
) -> None:
    """L3 stress test: C2 (full context again), S and R (whole history squeezed to ~100K). Resumable.
    S and R need their contexts first (ablation_l3.prep_squeeze); a subject without one is skipped."""
    import asyncio
    import time
    from datetime import datetime

    from hns.ablation_l3 import OUT, run_repeat, run_squeezed
    from hns.client import new_http
    from hns.runner import Limiter

    subs, arms_l = subjects.split(","), arms.split(",")

    async def main():
        lim = Limiter(concurrency=concurrency, tpm=tpm, inflight_tokens=inflight)
        async with new_http(timeout_s=3600) as http:
            async def go(arm, s):
                t0 = time.monotonic()
                try:
                    if arm == "C2":
                        r = await run_repeat(http, lim, name, s, effort)
                    else:
                        if not (OUT / name / "L3" / arm / s / "context.txt").exists():
                            print(f"{datetime.now():%H:%M:%S} skip L3 {arm} {s}: no context yet", flush=True)
                            return
                        r = await run_squeezed(http, lim, name, s, arm, effort)
                    print(f"{datetime.now():%H:%M:%S} done L3 {arm} {s}: {len(r['rows'])} rows, {r['parse']} ({(time.monotonic() - t0) / 60:.1f} min)", flush=True)
                except Exception as e:
                    print(f"{datetime.now():%H:%M:%S} FAIL L3 {arm} {s}: {type(e).__name__}: {str(e)[:300]}", flush=True)
            await asyncio.gather(*(go(a, s) for a in arms_l for s in subs))

    asyncio.run(main())


@abl_app.command("l3-stress-report")
def ablation_l3_stress_report(name: str = typer.Option("v1_ge200_run1")) -> None:
    """Score the L3 stress test -> reports/ablation_l3_stress.md. No model call."""
    import json

    from hns.ablation_l3 import stress_report

    r = stress_report(name)
    print(json.dumps(r["all"], indent=1))


@abl_app.command("l3-report")
def ablation_l3_report(
    name: str = typer.Option("v1_ge200_run1"),
    subjects: str = typer.Option("ai-coding-assistants,cloud-hosting-costs,css-frameworks,privacy-messengers,vcs-migrations,web-servers"),
) -> None:
    """Score the L3 ablation -> reports/ablation_l3.md. No model call."""
    import json

    from hns.ablation_l3 import score

    print(json.dumps(score(name, subjects.split(",")), indent=1))


l4_app = typer.Typer(no_args_is_help=True, help="L4: AI switching journeys, one context per batch of pseudonymous commenters.")
app.add_typer(l4_app, name="l4")


@l4_app.command("build")
def l4_build() -> None:
    """Pack the cohort's complete AI histories into shards under data/l4/ (no model call)."""
    import json

    from hns.l4 import build

    print(json.dumps(build()))


@l4_app.command("run")
def l4_run(
    effort: str = typer.Option("high"),
    concurrency: int = typer.Option(10),
    inflight: float = typer.Option(16e6),
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    """Run every shard not yet done. Resumable."""
    import asyncio
    import json
    import time
    from datetime import datetime

    from hns.client import new_http
    from hns.l4 import OUT, run_shard
    from hns.runner import Limiter

    meta = json.loads((OUT / "shards" / "index.json").read_text())
    todo = [m for m in meta if not (OUT / "out" / f"s{m['shard']:02d}.json").exists()]
    est = sum(m["est_tokens"] for m in todo)
    print(f"l4: {len(todo)} of {len(meta)} shards to run, {sum(m['authors'] for m in todo)} people, ≈{est / 1e6:.1f}M input, "
          f"≈${est / 1e6 * 0.10 + len(todo) * 60_000 / 1e6 * 0.50:.2f} list (60K output per shard assumed)", flush=True)
    if dry_run:
        return

    async def main():
        lim = Limiter(concurrency=concurrency, inflight_tokens=inflight)
        async with new_http(timeout_s=3600) as http:
            async def go(m):
                t0 = time.monotonic()
                try:
                    o = await run_shard(http, lim, m["shard"], effort)
                    print(f"{datetime.now():%H:%M:%S} done L4 s{m['shard']:02d}: {len(o['transitions'])} transitions, "
                          f"{len(o['summaries'])} summaries, parse {o['parse']} ({(time.monotonic() - t0) / 60:.0f} min)", flush=True)
                except Exception as e:
                    print(f"{datetime.now():%H:%M:%S} FAIL L4 s{m['shard']:02d}: {type(e).__name__}: {str(e)[:300]}", flush=True)
            await asyncio.gather(*(go(m) for m in todo))

    asyncio.run(main())


@l4_app.command("report")
def l4_report() -> None:
    """Aggregate the journeys (k >= 20 per number) -> site/data/l4.json. No model call."""
    import json

    from hns.l4 import aggregate

    print(json.dumps(aggregate(), indent=1, default=str))


@app.command("aipulse")
def aipulse_cmd() -> None:
    """AI Pulse aggregates from the AI Ledger (k >= 20 per published cell) -> site/data/aipulse.json. No model call."""
    from hns.aipulse import build

    d = build()
    t = d["totals"]
    print(f"aipulse: {t['mentions']:,} provider mentions in {t['comments']:,} comments by {t['authors']:,} hashed authors, "
          f"{t['first']} -> {t['last']}; providers with >= {d['k_min']} current users: {', '.join(d['providers'])}")


@app.command("aipulse-launches")
def aipulse_launches_cmd() -> None:
    """One Savant call over AI-titled 100+ point stories -> site/data/launches.json (launch markers)."""
    import asyncio

    from hns.aipulse import launches
    from hns.client import new_http

    async def main():
        async with new_http() as http:
            return await launches(http)

    ev = asyncio.run(main())
    print(f"launches: {len(ev)} events")
    for e in ev[:80]:
        print(f"  {e['date']} {e['p']:10s} {e['kind']:8s} {e['what']}")


@app.command("aipulse-verify")
def aipulse_verify_cmd(per_provider: int = typer.Option(100)) -> None:
    """Savant re-judges a stratified sample of 'current user' tags -> per-provider precision (no authors involved)."""
    import asyncio
    import json

    from hns.aipulse import verify_current
    from hns.client import new_http

    async def main():
        async with new_http() as http:
            return await verify_current(http, per_provider)

    print(json.dumps(asyncio.run(main()), indent=1))


nt_app = typer.Typer(no_args_is_help=True, help="New since training: what Savant works out about Jev from HN alone.")
app.add_typer(nt_app, name="newtech")


@nt_app.command("build")
def newtech_build() -> None:
    """Build the Jev dossier (no model call)."""
    import json

    from hns.newtech import build

    print(json.dumps(build()))


@nt_app.command("run")
def newtech_run(effort: str = typer.Option("high")) -> None:
    """One Savant call over the Jev dossier, then write site/data/newtech.json."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.newtech import publish, run

    async def main():
        async with new_http(timeout_s=3600) as http:
            return await run(http, effort)

    o = asyncio.run(main())
    print(json.dumps({"usage": o["usage"], "bad_ids": o["bad_ids"], "lines": len(o["rows"])}))
    publish()
    print(o["raw"])


@nt_app.command("subjects")
def newtech_subjects(only: str = typer.Option("", help="comma-separated subject ids; default all but jev")) -> None:
    """Deep dives on the other new things (one Savant call each, run together) plus a closed-book question per subject."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.newtech import SUBJECTS, closedbook_subjects, run_subjects

    sids = [s for s in (only.split(",") if only else SUBJECTS) if s != "jev"]

    async def main():
        async with new_http(timeout_s=3600) as http:
            return await asyncio.gather(run_subjects(http, sids), closedbook_subjects(http))

    outs, cb = asyncio.run(main())
    for sid, o in zip(sids, outs):
        print(sid, json.dumps({"usage": o["usage"], "bad_ids": o["bad_ids"], "lines": len(o["rows"])}))
    for sid, c in cb.items():
        print("CLOSED", sid, "|", c["answer"].replace("\n", " ")[:300])


@nt_app.command("closedbook")
def newtech_closedbook() -> None:
    """Control: ask Savant about Jev and the 200 discovered names with no HN text (a few cents)."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.newtech import closedbook

    async def main():
        async with new_http(timeout_s=3600) as http:
            return await closedbook(http)

    o = asyncio.run(main())
    known = [n for n, r in o["rows"].items() if r["said"] == "KNOWN"]
    print(json.dumps({"asked": o["asked"], "answered": o["answered"], "known": len(known),
                      "known_month_ok": sum(o["rows"][n]["month_ok"] for n in known)}))
    print(o["jev_answer"])
    for n in known:
        r = o["rows"][n]
        print("OK " if r["month_ok"] else "-- ", n, "|", r["month"], "| first HN", r["first_hn"], "|", r["what"])


@nt_app.command("discover")
def newtech_discover() -> None:
    """One Savant call over every 100+ point story of Jun-Dec 2026: what AI things are new, grouped (no name list)."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.newtech import discover

    async def main():
        async with new_http(timeout_s=3600) as http:
            return await discover(http)

    o = asyncio.run(main())
    miss = [n for n in o["new"] if not n["keyword_list_caught"]]
    print(json.dumps({"usage": o["usage"], "bad_ids": o["bad_ids"], "new": len(o["new"]), "groups": len(o["groups"]), "missed_by_keyword_list": len(miss)}))
    for n in o["new"]:
        print(("   " if n["keyword_list_caught"] else "MISS"), n["name"], "|", n["kind"], "|", n["group"], "|", n["what"])


@app.command("ai-select")
def ai_select_cmd(
    first: str = typer.Option(..., "--from"),
    last: str = typer.Option(..., "--to"),
    target: int = typer.Option(150_000, help="Target est. tokens per window"),
    name: str = typer.Option(None),
) -> None:
    """Select AI-related text (AI-titled threads whole, AI-mentioning comments with parent) into windows."""
    from hns.ai_select import build

    build(first, last, target, name)


@app.command("eval")
def eval_cmd(
    name: str = typer.Argument("p1", help="p1 | ai"),
    effort: str = typer.Option("low"),
) -> None:
    """Golden eval on a synthetic window (small Savant call)."""
    import json

    from hns.evals import main, main_ai

    res = {"p1": main, "ai": main_ai}[name](effort)
    print(json.dumps(res, indent=1))
    print(f"{name} golden @ {effort}: {res['passed']}/{res['total']} passed")


@app.command("status")
def status_cmd(minutes: int = typer.Option(10, help="Throughput window")) -> None:
    """Progress per pass and recent throughput from the ledger."""
    from hns.status import status

    print(status(minutes))


pel_app = typer.Typer(no_args_is_help=True, help="Easter egg: the pelican test on HN, and Savant's own pelican.")
app.add_typer(pel_app, name="pelican")


@pel_app.command("build")
def pelican_build() -> None:
    """Build the pelican dossier and its deterministic tables (no model call)."""
    import json

    from hns.pelican import build

    print(json.dumps(build()))


@pel_app.command("run")
def pelican_run(effort: str = typer.Option("high"), force: bool = typer.Option(False)) -> None:
    """Three Savant calls: the history, a cold drawing, and a drawing after reading HN. Resumable."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.pelican import run

    async def main():
        async with new_http(timeout_s=3600) as http:
            return await run(http, effort, force)

    o = asyncio.run(main())
    print(json.dumps({k: {"usage": v["usage"], "finish": v["finish"]} for k, v in o.items()}, indent=1))


@pel_app.command("publish")
def pelican_publish() -> None:
    """Filter, check quotes, clean the SVGs -> site/data/pelican.json and site/pelican_*.svg (no model call)."""
    import json

    from hns.pelican import publish

    print(json.dumps(publish(), indent=1))


@app.command("cost")
def cost_cmd(since: str = typer.Option(None, help="ISO timestamp (UTC), e.g. 2026-12-11T05:00")) -> None:
    """Ledger totals per pass: tokens, cached, reasoning, list $ and Opus-equivalent $."""
    from hns.status import cost

    print(cost(since))


@app.command("version")
def version_cmd() -> None:
    """Print the package version."""
    from importlib.metadata import version

    print(version("hn-hindsight"))



hired_app = typer.Typer(no_args_is_help=True, help="How many HN commenters say they got hired through HN?")
app.add_typer(hired_app, name="hired")


@hired_app.command("build")
def hired_build() -> None:
    """Candidates + deterministic tables (no model call)."""
    import json

    from hns.hired import build

    print(json.dumps(build(), indent=1))


@hired_app.command("run")
def hired_run(effort: str = typer.Option("high"), force: bool = typer.Option(False)) -> None:
    """One Savant call per window: tag every candidate. Resumable."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.hired import run

    async def main():
        async with new_http(timeout_s=3600) as http:
            return await run(http, effort, force)

    print(json.dumps(asyncio.run(main()), indent=1))


@hired_app.command("publish")
def hired_publish() -> None:
    """Count the tags per year, check quotes -> runs/hired/summary.json (no model call)."""
    import json

    from hns.hired import publish

    print(json.dumps(publish(), indent=1))


@hired_app.command("site")
def hired_site() -> None:
    """Write site/data/hired.json for the Misc tab from the published tags (no model call)."""
    import json

    from hns.hired import site

    print(json.dumps(site(), indent=1))


one_app = typer.Typer(no_args_is_help=True, help='"1-star review" headlines: is HN turning into a complaints desk?')
app.add_typer(one_app, name="onestar")


@one_app.command("fetch")
def onestar_fetch() -> None:
    """Every story with 100+ points from the public Algolia HN Search API (no author field) -> data/onestar/stories.parquet.
    The Hugging Face dump froze points and comment counts for Dec 2022-Nov 2023 and Jan-Aug 21 2026."""
    import json

    from hns.onestar import fetch

    print(json.dumps(fetch(), indent=1))


@one_app.command("build")
def onestar_build() -> None:
    """Popular non-political titles (Algolia list) -> shuffled 1,000-title files (no model call)."""
    import json

    from hns.onestar import build, dense_build

    print(json.dumps(build() | dense_build(), indent=1))


@one_app.command("run")
def onestar_run(stage: str = typer.Option("dense", help="dense (every title) or kind (what kind of headline each hit is); both low effort"),
                effort: str = typer.Option(""), force: bool = typer.Option(False), conc: int = typer.Option(9)) -> None:
    """One Savant call per file; resumable. Run `kind` after `dense` (it builds its files from the dense hits)."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.onestar import _stage, run, verify_build

    if stage in ("kind", "verify"):  # verify = the retired yes/no re-check
        print(json.dumps(verify_build()))
    names = sorted(p.stem for p in _stage(stage)[0].glob("*.txt"))

    async def main():
        async with new_http(timeout_s=1800, max_conns=16) as http:
            return await run(http, names, stage, effort or ("high" if stage == "verify" else "low"), force, conc)

    res = asyncio.run(main())
    print(json.dumps({"files": len(res), "finish": {f: sum(r["finish"] == f for r in res.values()) for f in {r["finish"] for r in res.values()}}}))


@one_app.command("publish")
def onestar_publish() -> None:
    """Count per year and quarter -> runs/onestar/summary.json and site/data/onestar.json (no model call)."""
    import json

    from hns.onestar import publish

    print(json.dumps(publish(), indent=1))


wv_app = typer.Typer(no_args_is_help=True, help="Waves: the topics HN got swept up in, and how big each one was.")
app.add_typer(wv_app, name="waves")


@wv_app.command("fetch")
def waves_fetch(since: str = typer.Option("2026-12-01")) -> None:
    """Top up the onestar story list with recent stories (10+ points) from the public Algolia API (no author field)."""
    import json

    from hns.waves import fetch_recent

    print(json.dumps(fetch_recent(since), indent=1))


@wv_app.command("build")
def waves_build() -> None:
    """Popular non-political titles -> history.txt (date order) and shuffled 1,000-title tag files; complaint candidates (no model call)."""
    import json

    from hns.waves import build, complaints_build

    print(json.dumps(build() | {"complaints": complaints_build()}, indent=1))


@wv_app.command("discover")
def waves_discover(pilot: bool = typer.Option(False, help="every 10th title only"), effort: str = typer.Option("high"),
                   force: bool = typer.Option(False)) -> None:
    """One Savant call over every popular title in date order: it names the waves (resumable)."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.waves import catalog, discover

    async def main():
        async with new_http(timeout_s=3600, max_conns=4) as http:
            return await discover(http, pilot, effort, force)

    d = asyncio.run(main())
    print(json.dumps({"usage": d["usage"], "finish": d["finish"], "waves": [w["name"] for w in catalog(pilot)["waves"]]}, indent=1))


@wv_app.command("run")
def waves_run(stage: str = typer.Option("tag", help="tag (every title) or complaints; add -pilot to use the pilot catalog"),
              files: str = typer.Option("", help="comma-separated file names (default: all)"),
              effort: str = typer.Option("low"), force: bool = typer.Option(False), conc: int = typer.Option(9)) -> None:
    """One Savant call per file; resumable."""
    import asyncio
    import json

    from hns.client import new_http
    from hns.waves import _stage, run

    names = files.split(",") if files else sorted(p.stem for p in _stage(stage)[0].glob("*.txt"))

    async def main():
        async with new_http(timeout_s=1800, max_conns=16) as http:
            return await run(http, names, stage, effort, force, conc)

    res = asyncio.run(main())
    print(json.dumps({"files": len(res), "finish": {f: sum(r["finish"] == f for r in res.values()) for f in {r["finish"] for r in res.values()}},
                      "list_cost": round(sum(r["usage"]["list_cost"] for r in res.values()), 3)}))


@wv_app.command("publish")
def waves_publish() -> None:
    """Monthly counts per wave and family -> runs/waves/summary.json and site/data/waves.json (no model call)."""
    import json

    from hns.waves import publish

    print(json.dumps(publish(), indent=1))


if __name__ == "__main__":
    app()

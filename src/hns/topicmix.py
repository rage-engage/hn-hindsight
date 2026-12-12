"""Topic mix (SPEC §6): what is HN about, by year and month, from the story labels.

Labels cover every story with >= 10 comments plus a deterministic 1-in-50 sample of the
rest (passes/labels.py). Sampled stories are weighted x50 when estimating submission
shares; attention shares (comments, points) are dominated by labeled >= 10-comment stories
and use the same weights.
"""

from __future__ import annotations

import json

import pyarrow as pa

from hns.config import DATA, REPORTS, RUNS
from hns.pack import _con, _src, source_files
from hns.passes.labels import MIN_COMMENTS, SAMPLE_MOD
from hns.schemas.p1 import BUCKETS

OUT = DATA / "topicmix"
GROUP = {b: b[0] for b in BUCKETS}  # A / B / C


PACKS = "labels-all,labels-tail"  # the tail pack covers stories after labels-all was built (Aug-Dec 2026)


def load_labels(name: str = PACKS) -> pa.Table:
    labels: dict[int, str] = {}
    for pack in name.split(","):
        for f in sorted((RUNS / "labels" / pack).glob("b[0-9]*.json")):
            for k, v in json.loads(f.read_text())["labels"].items():
                labels.setdefault(int(k), v)
    return pa.table({"id": list(labels), "bucket": list(labels.values())})


def build(name: str = PACKS) -> str:
    OUT.mkdir(parents=True, exist_ok=True)
    con = _con()
    con.register("lab", load_labels(name))
    con.execute(f"""CREATE TABLE st AS
        SELECT s.id, s.time, s.score, s.descendants, l.bucket, left(l.bucket, 1) AS grp,
               CASE WHEN s.descendants >= {MIN_COMMENTS} THEN 1 ELSE {SAMPLE_MOD} END AS w
        FROM {_src(source_files())} s JOIN lab l USING (id)
        WHERE s.type = 1""")
    for period, fmt in (("year", "%Y"), ("month", "%Y-%m")):
        con.execute(f"""COPY (
            SELECT strftime(time, '{fmt}') AS {period}, bucket, grp,
                   sum(w) AS submissions_est, sum(descendants) AS comments, sum(score) AS points, count(*) AS labeled
            FROM st GROUP BY 1, 2, 3 ORDER BY 1, 2
        ) TO '{OUT / f"by_{period}.parquet"}' (FORMAT parquet)""")
    rows = con.execute(f"""
        WITH y AS (SELECT strftime(time, '%Y') yr, grp, sum(w) sub, sum(descendants) com FROM st GROUP BY 1, 2),
             t AS (SELECT yr, sum(sub) ts, sum(com) tc FROM y GROUP BY 1)
        SELECT yr, grp, sub / ts, com / tc FROM y JOIN t USING (yr) ORDER BY 1, 2""").fetchall()
    table: dict[str, dict] = {}
    for yr, grp, s, c in rows:
        table.setdefault(yr, {})[grp] = (s, c)
    lines = ["# Topic mix: what is HN about?", "",
             f"From `runs/labels/{name}`: every story with ≥{MIN_COMMENTS} comments plus a 1-in-{SAMPLE_MOD} sample of the rest "
             f"(weighted ×{SAMPLE_MOD}). A = hacking & startups, B = other intellectual curiosity, C = off-topic (C1 politics is count-only).", "",
             "| Year | A submissions | B submissions | C submissions | A comments | B comments | C comments |", "|---|---|---|---|---|---|---|"]
    for yr, g in sorted(table.items()):
        f = lambda k, i: f"{g.get(k, (0, 0))[i] * 100:.0f}%"  # noqa: E731
        lines.append(f"| {yr} | {f('A', 0)} | {f('B', 0)} | {f('C', 0)} | {f('A', 1)} | {f('B', 1)} | {f('C', 1)} |")
    text = "\n".join(lines) + "\n"
    (REPORTS / "topic_mix.md").write_text(text)
    print(text)
    return text

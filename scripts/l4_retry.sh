#!/bin/sh
# Waits for the L4 run <pid>, moves low-coverage batch outputs aside, then reruns missing batches (up to 2 rounds).
pid=$1
while kill -0 "$pid" 2>/dev/null; do sleep 20; done
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.."
for round in 1 2; do
  uv run python - <<'PY' >> runs/l4.log 2>&1
import json, shutil
from datetime import datetime, timezone
from hns.l4 import OUT, MIN_COVERAGE
moved = 0
for f in sorted((OUT / "out").glob("s*.json")):
    o = json.loads(f.read_text())
    if o["parse"].get("coverage", 1) < MIN_COVERAGE:
        (OUT / "_suspect").mkdir(exist_ok=True)
        shutil.move(f, OUT / "_suspect" / f"{f.stem}.{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json")
        moved += 1
print(f"l4 retry: moved {moved} low-coverage batch outputs aside")
PY
  caffeinate -dimsu uv run hns l4 run --concurrency 9 --inflight 4.5e6 --effort high >> runs/l4.log 2>&1
done

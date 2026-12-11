#!/bin/sh
# L1 -> L2 -> L3 over the curated catalog, 3 calls in flight.
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.."
for t in L1 L2 L3; do
  caffeinate -dimsu uv run hns lc run runs/judge/v1_curated.json --task $t --name v1_ge200_run1 --concurrency 3 >> runs/lc_v1.log 2>&1
done

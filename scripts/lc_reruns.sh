#!/bin/sh
# After the L1 -> L2 -> L3 chain: re-run any subject without a valid output (failed, truncated or suspect).
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.."
while kill -0 "$1" 2>/dev/null; do sleep 20; done
for t in L2 L1 L3; do
  caffeinate -dimsu uv run hns lc run runs/judge/v1_curated.json --task $t --name v1_ge200_run1 --concurrency 3 >> runs/lc_v1.log 2>&1
done

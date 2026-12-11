#!/bin/sh
# Waits for <pid>, then runs the AI Ledger over the listed packs, one after another.
pid=$1; shift
while kill -0 "$pid" 2>/dev/null; do sleep 20; done
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.."
for p in "$@"; do
  while [ ! -f "data/windows/$p/pack.json" ]; do sleep 30; done
  caffeinate -dimsu uv run hns run ai --pack "$p" --effort low --concurrency 6 >> runs/ai_ledger_chain.log 2>&1
done

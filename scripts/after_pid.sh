#!/bin/sh
# Usage: scripts/after_pid.sh <pid> <log> <hns args...>
# Waits for <pid> to exit, then runs `uv run hns <args>` under caffeinate, appending to <log>.
pid=$1; log=$2; shift 2
while kill -0 "$pid" 2>/dev/null; do sleep 20; done
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")/.." && caffeinate -dimsu uv run hns "$@" >> "$log" 2>&1

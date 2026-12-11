"""Paths, constants and environment loading. Never prints secret values."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW = DATA / "raw"
WINDOWS = DATA / "windows"
RUNS = ROOT / "runs"
REPORTS = ROOT / "reports"
LEDGER = RUNS / "ledger.jsonl"

HF_REPO = "open-index/hacker-news"
# Complete months only (SPEC §3).
CUTOFF_FIRST = "2006-10"
CUTOFF_LAST = "2026-11"

BASE_URL = "https://api.subq.ai/v1"
MODEL = "subq-savant-1.4"
CONTEXT_LIMIT = 4_194_304

# $ per million tokens
PRICE = {"input": 0.10, "cached": 0.01, "output": 0.50}
OPUS_PRICE = {"input": 4.00, "cached": 0.20, "output": 20.00}


def load_env() -> None:
    load_dotenv(ROOT / ".env", override=False)


def api_key() -> str:
    load_env()
    key = os.environ.get("SUBQ_API_KEY")
    if not key:
        raise RuntimeError("SUBQ_API_KEY is not set (expected in .env)")
    return key


def list_cost(prompt: int, cached: int, completion: int, price: dict = PRICE) -> float:
    uncached = max(prompt - cached, 0)
    return (uncached * price["input"] + cached * price["cached"] + completion * price["output"]) / 1e6

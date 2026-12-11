"""Savant client: raw SSE streaming over httpx, retries, usage capture and the ledger.

We parse the SSE stream ourselves so that a stream which ends without `data: [DONE]`
is treated as failed (SPEC §4). Every attempt, successful or not, is appended to
runs/ledger.jsonl. The API key lives only in the client's Authorization header and
is never logged.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

import httpx

from hns.config import BASE_URL, CONTEXT_LIMIT, LEDGER, MODEL, OPUS_PRICE, api_key, list_cost

RETRYABLE_STATUS = {429, 500, 502, 503, 504, 529}


class SavantError(Exception):
    def __init__(
        self,
        msg: str,
        *,
        status: int | None = None,
        body: str | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ):
        super().__init__(msg)
        self.status = status
        self.body = body
        self.retryable = retryable
        self.retry_after = retry_after


@dataclass
class CallResult:
    content: str | None
    reasoning: str
    finish_reason: str | None
    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int
    reasoning_tokens: int
    ttft_s: float | None  # first streamed token of any kind (reasoning or content)
    ttfc_s: float | None  # first content token
    latency_s: float
    request_id: str | None
    upstream_ms: int | None
    attempts: int = 1

    @property
    def list_cost(self) -> float:
        return list_cost(self.prompt_tokens, self.cached_tokens, self.completion_tokens)

    @property
    def opus_cost(self) -> float:
        return list_cost(self.prompt_tokens, self.cached_tokens, self.completion_tokens, OPUS_PRICE)

    def parsed(self) -> Any:
        if self.content is None:
            raise SavantError(f"no content (finish_reason={self.finish_reason})")
        return json.loads(self.content)


def window_messages(window_text: str, instructions: str, system: str) -> list[dict]:
    """Canonical layout for every pass that reads a window (P1, P3, AI Ledger).

    The window is its own first user message, byte-identical across passes, and the pass
    instructions follow as a second user message. Send `cache_key=<window_id>` too.
    Measured in Phase 0 (reports/api_probe.md): window + instructions in ONE message gets
    zero cache hits, because routing to the server holding the cache keys on the first
    user message (or on prompt_cache_key).
    """
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": window_text},
        {"role": "user", "content": instructions},
    ]


def prompt_hash(messages: list[dict]) -> str:
    blob = json.dumps(messages, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()[:16]


def new_http(timeout_s: float = 1800, max_conns: int = 64) -> httpx.AsyncClient:
    """Long read timeout: a 4M-token prefill can stream nothing for minutes."""
    return httpx.AsyncClient(
        base_url=BASE_URL,
        headers={"Authorization": f"Bearer {api_key()}"},
        timeout=httpx.Timeout(timeout_s, connect=30.0),
        limits=httpx.Limits(max_connections=max_conns, max_keepalive_connections=max_conns),
    )


def _retry_after(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except ValueError:
        return None


def ledger_write(rec: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with open(LEDGER, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


async def _stream_once(http: httpx.AsyncClient, body: dict) -> CallResult:
    t0 = time.monotonic()
    ttft = ttfc = None
    content: list[str] = []
    reasoning: list[str] = []
    finish = None
    usage: dict = {}
    done = False

    async with http.stream("POST", "/chat/completions", json=body) as r:
        request_id = r.headers.get("x-request-id")
        upstream = r.headers.get("x-subq-relay-upstream-time-ms")
        if r.status_code != 200:
            text = (await r.aread()).decode(errors="replace")[:2000]
            raise SavantError(
                f"HTTP {r.status_code}: {text}",
                status=r.status_code,
                body=text,
                retryable=r.status_code in RETRYABLE_STATUS,
                retry_after=_retry_after(r.headers.get("retry-after")),
            )
        async for line in r.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                done = True
                break
            chunk = json.loads(data)
            if chunk.get("error"):
                raise SavantError(f"stream error: {json.dumps(chunk['error'])[:1000]}", retryable=True)
            if chunk.get("usage"):
                usage = chunk["usage"]
            for ch in chunk.get("choices") or []:
                d = ch.get("delta") or {}
                r_txt = d.get("reasoning") or d.get("reasoning_content")
                now = time.monotonic() - t0
                if r_txt:
                    ttft = now if ttft is None else ttft
                    reasoning.append(r_txt)
                if d.get("content"):
                    ttft = now if ttft is None else ttft
                    ttfc = now if ttfc is None else ttfc
                    content.append(d["content"])
                if ch.get("finish_reason"):
                    finish = ch["finish_reason"]

    if not done:
        raise SavantError("stream ended without [DONE]", retryable=True)
    if not content and not reasoning and not usage and finish is None:
        # Seen 2026-12-11: [DONE] after ~15 min with no choices and no usage. Treat as a failed call.
        raise SavantError("empty stream: [DONE] with no content, reasoning or usage", retryable=True)
    if not usage and finish is None:
        # Seen 2026-12-11 23:52 JST: the same server event, but one stream had already sent one line of
        # content. [DONE] with no finish_reason and no usage means the answer was cut, not finished.
        raise SavantError("truncated stream: [DONE] with no finish_reason or usage", retryable=True)

    ptd = usage.get("prompt_tokens_details") or {}
    ctd = usage.get("completion_tokens_details") or {}
    return CallResult(
        content="".join(content) if content else None,
        reasoning="".join(reasoning),
        finish_reason=finish,
        prompt_tokens=usage.get("prompt_tokens", 0),
        cached_tokens=ptd.get("cached_tokens") or 0,
        completion_tokens=usage.get("completion_tokens", 0),
        reasoning_tokens=ctd.get("reasoning_tokens") or 0,
        ttft_s=ttft,
        ttfc_s=ttfc,
        latency_s=time.monotonic() - t0,
        request_id=request_id,
        upstream_ms=int(upstream) if upstream and upstream.isdigit() else None,
    )


async def chat(
    http: httpx.AsyncClient,
    messages: list[dict],
    *,
    max_tokens: int,
    meta: dict | None = None,
    reasoning_effort: str | None = None,
    response_format: dict | None = None,
    model: str = MODEL,
    max_attempts: int = 6,
    est_prompt_tokens: int | None = None,
    cache_key: str | None = None,
    extra_body: dict | None = None,
) -> CallResult:
    """One streamed chat call with retries. Every attempt is written to the ledger.

    `meta` carries ledger fields: pass, window, race, schema_version, label.
    A `finish_reason == "length"` result is returned, not raised: the caller decides
    whether to retry with a higher cap or split the call.
    """
    meta = meta or {}
    if est_prompt_tokens is not None and est_prompt_tokens + max_tokens > CONTEXT_LIMIT:
        raise ValueError(f"input ({est_prompt_tokens}) + max_tokens ({max_tokens}) > {CONTEXT_LIMIT}")

    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if reasoning_effort:
        body["reasoning_effort"] = reasoning_effort
    if response_format:
        body["response_format"] = response_format
    if cache_key:
        body["prompt_cache_key"] = cache_key
    if extra_body:
        body.update(extra_body)

    base = {
        "pass": meta.get("pass"),
        "window": meta.get("window"),
        "race": meta.get("race"),
        "label": meta.get("label"),
        "schema_version": meta.get("schema_version"),
        "model": model,
        "effort": reasoning_effort,
        "max_tokens": max_tokens,
        "prompt_hash": prompt_hash(messages),
    }

    for attempt in range(1, max_attempts + 1):
        t0 = time.monotonic()
        ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            res = await _stream_once(http, body)
        except (SavantError, httpx.TransportError, json.JSONDecodeError) as e:
            status = getattr(e, "status", None)
            retryable = e.retryable if isinstance(e, SavantError) else True
            ledger_write(
                base
                | {
                    "ts": ts,
                    "attempt": attempt,
                    "ok": False,
                    "status": status,
                    "error": f"{type(e).__name__}: {e}"[:500],
                    "latency_s": round(time.monotonic() - t0, 2),
                }
            )
            if not retryable or attempt == max_attempts:
                raise
            ra = getattr(e, "retry_after", None)
            delay = ra if ra else min(300.0, 5.0 * 2 ** (attempt - 1)) * (0.5 + random.random())
            await asyncio.sleep(delay)
            continue

        res.attempts = attempt
        rec = asdict(res)
        rec.pop("content")
        rec.pop("reasoning")
        ledger_write(
            base
            | rec
            | {
                "ts": ts,
                "attempt": attempt,
                "ok": True,
                "list_cost": round(res.list_cost, 6),
                "opus_cost": round(res.opus_cost, 6),
            }
        )
        return res

    raise AssertionError("unreachable")

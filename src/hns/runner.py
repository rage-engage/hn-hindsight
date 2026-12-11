"""Pipelined runner: keeps the org limits busy without tripping them.

SubQ limits (reports/api_probe.md): 10 concurrent requests, 5M input tokens/min
(cached tokens count), 5M input tokens in flight. A worker pool starts the next
window as soon as one finishes, gated by a limiter that tracks calls in flight,
tokens in flight and input tokens sent in the last 60 s. The client retries 429s.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque


class Limiter:
    def __init__(self, concurrency: int = 9, tpm: float = 4.8e6, inflight_tokens: float = 4.7e6):
        self.concurrency = concurrency
        self.tpm = tpm
        self.inflight_cap = inflight_tokens
        self.active = 0
        self.inflight = 0
        self.sent: deque[tuple[float, int]] = deque()
        self.cond = asyncio.Condition()

    def _recent(self, now: float) -> int:
        while self.sent and now - self.sent[0][0] > 60:
            self.sent.popleft()
        return sum(n for _, n in self.sent)

    async def acquire(self, tokens: int) -> None:
        async with self.cond:
            while True:
                now = time.monotonic()
                recent = self._recent(now)
                if (
                    self.active < self.concurrency
                    and (self.inflight + tokens <= self.inflight_cap or self.active == 0)
                    and (recent + tokens <= self.tpm or not self.sent)
                ):
                    break
                wait = 60 - (now - self.sent[0][0]) + 0.5 if self.sent and self.active < self.concurrency else 5
                try:
                    await asyncio.wait_for(self.cond.wait(), timeout=max(wait, 0.5))
                except TimeoutError:
                    pass
            self.active += 1
            self.inflight += tokens
            self.sent.append((time.monotonic(), tokens))

    async def release(self, tokens: int) -> None:
        async with self.cond:
            self.active -= 1
            self.inflight -= tokens
            self.cond.notify_all()

    def tokens_last_minute(self) -> int:
        return self._recent(time.monotonic())


async def run_pool(items: list, worker, *, concurrency: int, cost_of, on_done=None, on_error=None) -> dict:
    """Run `worker(item)` over items with at most `concurrency` in flight, gated by the Limiter."""
    lim = Limiter(concurrency=concurrency)
    q: asyncio.Queue = asyncio.Queue()
    for it in items:
        q.put_nowait(it)
    stats = {"ok": 0, "failed": 0, "t0": time.monotonic()}

    async def loop():
        while True:
            try:
                it = q.get_nowait()
            except asyncio.QueueEmpty:
                return
            n = cost_of(it)
            await lim.acquire(n)
            try:
                res = await worker(it)
                stats["ok"] += 1
                if on_done:
                    on_done(it, res, stats, lim)
            except Exception as e:  # keep the pool alive; failures are listed and re-run later
                stats["failed"] += 1
                if on_error:
                    on_error(it, e, stats)
            finally:
                await lim.release(n)

    await asyncio.gather(*(loop() for _ in range(concurrency)))
    stats["wall_s"] = round(time.monotonic() - stats["t0"])
    return stats

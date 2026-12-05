"""Seeded random streams, one per purpose, derived from a single run seed.

- One root seed per run.
- Each stream is keyed by (purpose, context), e.g. "shuffle/ante=2/round=1" or "shop/ante=2".
- A draw is counter-based: value = splitmix64(stream_seed ^ splitmix64(counter)), where
  stream_seed = blake2b(key, key=root_seed). Only the per-stream counter changes, and it lives
  in RngState.counters. Each draw is a pure function of (root, key, counter).
- Streams never share a counter, so changing shop logic cannot reorder a later round's deck.

Portable by construction: integer arithmetic and blake2b only. No hash(), no random.Random.
"""
from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TypeVar

_MASK = (1 << 64) - 1

T = TypeVar("T")


def _splitmix64(x: int) -> int:
    x = (x + 0x9E3779B97F4A7C15) & _MASK
    z = x
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK
    return z ^ (z >> 31)


def _stream_seed(root_seed: int, key: str) -> int:
    digest = hashlib.blake2b(
        key.encode("utf-8"),
        digest_size=8,
        key=(root_seed & _MASK).to_bytes(8, "little"),
    ).digest()
    return int.from_bytes(digest, "little")


def stream_key(purpose: str, **context: int) -> str:
    """stream_key("shuffle", ante=2, round=1) -> "shuffle/ante=2/round=1" (keywords sorted)."""
    parts = [purpose] + [f"{name}={value}" for name, value in sorted(context.items())]
    return "/".join(parts)


def keyed_value(seed: int, key: str) -> int:
    """A 64-bit value that is a pure function of (seed, key), with no state to advance.

    Joker rolls use it: the engine draws one seed per group of hooks from a stream (state.rng),
    and each roll inside the group is keyed by the joker and the card, so hooks stay pure.
    """
    return _splitmix64(_stream_seed(seed, key))


@dataclass(frozen=True, slots=True)
class RngState:
    root_seed: int
    counters: dict[str, int] = field(default_factory=dict)  # draws made per stream key

    @staticmethod
    def from_seed(root_seed: int) -> RngState:
        return RngState(root_seed=root_seed, counters={})

    def _next_raw(self, key: str) -> tuple[int, RngState]:
        counter = self.counters.get(key, 0)
        base = _stream_seed(self.root_seed, key)
        value = _splitmix64(base ^ _splitmix64(counter))
        counters = dict(self.counters)
        counters[key] = counter + 1
        return value, RngState(root_seed=self.root_seed, counters=counters)

    def draw_int(self, key: str, low: int, high: int) -> tuple[int, RngState]:
        """Uniform int in [low, high] (inclusive) from the stream `key`."""
        if high < low:
            raise ValueError(f"empty range [{low}, {high}]")
        raw, state = self._next_raw(key)
        return low + raw % (high - low + 1), state

    def draw_index(self, key: str, n: int) -> tuple[int, RngState]:
        """Uniform index in [0, n)."""
        if n <= 0:
            raise ValueError("n must be positive")
        return self.draw_int(key, 0, n - 1)

    def draw_weighted(self, key: str, weights: Sequence[float]) -> tuple[int, RngState]:
        """Index i with probability weights[i] / sum(weights), from the stream `key`.

        Zero weights are never chosen. The draw is one counter step, like draw_int.
        """
        if not weights or any(w < 0 for w in weights) or sum(weights) <= 0:
            raise ValueError("weights must be non-negative, with a positive total")
        raw, state = self._next_raw(key)
        target = (raw / 2**64) * sum(weights)
        running = 0.0
        for index, weight in enumerate(weights):
            running += weight
            if target < running:
                return index, state
        last = max(i for i, w in enumerate(weights) if w > 0)  # guards float rounding at the end
        return last, state

    def shuffle(self, key: str, items: tuple[T, ...]) -> tuple[tuple[T, ...], RngState]:
        """Fisher-Yates shuffle driven by the stream `key`. Returns the new tuple and state."""
        work = list(items)
        state = self
        for i in range(len(work) - 1, 0, -1):
            j, state = state.draw_index(key, i + 1)
            work[i], work[j] = work[j], work[i]
        return tuple(work), state

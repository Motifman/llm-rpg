from __future__ import annotations

import json
import random


class SeedableRandomSource:
    def __init__(self, seed: int | None = None) -> None:
        self._random = random.Random(seed)

    @classmethod
    def from_state(cls, state: str) -> SeedableRandomSource:
        version, internal, gauss_next = json.loads(state)
        source = cls()
        source._random.setstate((version, tuple(internal), gauss_next))
        return source

    def state(self) -> str:
        """続きの run が、通しで回した run と同じ乱数の並びを引けるように、止めるときに残す。"""
        version, internal, gauss_next = self._random.getstate()
        return json.dumps([version, list(internal), gauss_next])

    def next_fraction(self) -> float:
        return self._random.random()

"""② 소점수 (CLAUDE.md §4.5): clamp((x-lo)/(hi-lo), 0, 1); dir=down이면 1-x."""
from __future__ import annotations


def normalize(value: float, lo: float, hi: float, dir: str) -> float:
    x = (value - lo) / (hi - lo)
    x = max(0.0, min(1.0, x))
    return 1.0 - x if dir == "down" else x

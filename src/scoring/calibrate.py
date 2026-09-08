"""④ 보정 (CLAUDE.md §4.5). 기본값 Identity — 라벨 확보 전(M6 전) 회귀 구현 금지(anti-goal §8-3)."""
from __future__ import annotations

from typing import Protocol

from src.ir.schema import IR


class Calibrator(Protocol):
    def apply(self, dims: dict[str, float], ir: IR) -> dict[str, float]: ...
    def provenance(self) -> str: ...


class IdentityCalibrator:
    def apply(self, dims: dict[str, float], ir: IR) -> dict[str, float]:
        return dict(dims)

    def provenance(self) -> str:
        return "identity"

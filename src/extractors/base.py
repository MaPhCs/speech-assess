"""Extractor 계약 (CLAUDE.md §4.1의 Protocol을 그대로 코드화).

- 반환은 네임스페이스 평평한 float만 (예: "fluency.mlr_sec"). 중첩 금지 — 보정기가 고정 길이
  벡터를 요구한다.
- 의존성 미충족 → 명시적 실패. 조용한 0 반환은 최우선 금지사항(anti-goal §8-2).
- IR-only 추출기(이식성 高, 오디오 없이 테스트 가능) 우선. audio 추출기는 최소.
"""
from __future__ import annotations

from typing import Protocol

from src.ir.schema import IR


class Extractor(Protocol):
    name: str
    requires: set[str]
    lang_scope: str

    def extract(self, ir: IR) -> dict[str, float]: ...


class ExtractorDependencyError(ValueError):
    """requires에 선언된 IR 필드가 비어있거나 조건을 만족하지 못할 때. 조용한 0 대신 이걸 던진다."""

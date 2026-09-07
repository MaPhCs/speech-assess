"""LLM 백엔드 계약 (CLAUDE.md §4.3 Protocol을 그대로 코드화) + 공통 유틸.

규칙 (§4.3, 전부 강제):
  - temperature=0, JSON 스키마 강제, 파싱 실패 → 명시적 오류 (조용한 0 금지)
  - 로컬 소형 모델일 때 self-consistency: 동일 입력 3회 채점 → 중앙값 채택
  - 모든 judge 결과에 judge_backend 기록 → 리포트 provenance로 전파
"""
from __future__ import annotations

import json
import re
import statistics
from typing import Protocol

import jsonschema


class LLMBackend(Protocol):
    name: str  # "api.anthropic" | "local.exaone-3.5-7.8b-q4"

    def complete(
        self, system: str, user: str, schema: dict | None = None, temperature: float = 0.0
    ) -> str: ...


class LLMParseError(ValueError):
    """LLM 출력이 JSON으로 파싱 안 되거나 schema를 못 만족할 때. 조용한 0 금지(anti-goal §8-2)."""


_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


def parse_json_response(text: str, schema: dict | None = None) -> dict:
    """LLM 원문에서 JSON을 뽑아 파싱하고, schema가 있으면 검증한다. 실패 시 명시적 예외."""
    match = _JSON_BLOCK_RE.search(text)
    candidate = match.group(0) if match else text
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError as e:
        raise LLMParseError(f"JSON 파싱 실패: {e}\n원문: {text!r}") from e

    if schema is not None:
        try:
            jsonschema.validate(data, schema)
        except jsonschema.ValidationError as e:
            raise LLMParseError(f"schema 불일치: {e.message}\n데이터: {data!r}") from e

    return data


def attach_provenance(result: dict, backend: LLMBackend) -> dict:
    """모든 judge 결과에 judge_backend를 기록 (§4.3 규칙)."""
    return {**result, "judge_backend": backend.name}


def self_consistency_median(
    backend: LLMBackend,
    system: str,
    user: str,
    schema: dict | None = None,
    n: int = 3,
) -> tuple[dict, list[dict]]:
    """동일 입력 n회 채점 → 숫자 필드는 키별 중앙값, 비숫자 필드는 첫 샘플 값 사용.

    "3회→중앙값"이 criteria별 다차원 JSON(예: {"task_completion":0.8,...})에 어떻게
    적용되는지는 문서에 안 나와 있어 여기서 확정: 각 숫자 필드에 개별적으로 median을 적용한다
    (필드 단위 median — 필드 간 결합 방식과 무관하게 항상 적용 가능한 가장 단순한 해석).

    반환: (median_result, raw_samples) — raw_samples는 리포트 provenance/디버깅용으로 보존.
    """
    if n < 1:
        raise ValueError("n >= 1 이어야 함")

    samples = [
        parse_json_response(backend.complete(system, user, schema=schema, temperature=0.0), schema)
        for _ in range(n)
    ]

    numeric_keys = {k for k, v in samples[0].items() if isinstance(v, (int, float))}
    aggregated: dict = {}
    for k in samples[0]:
        if k in numeric_keys:
            aggregated[k] = statistics.median(s[k] for s in samples if k in s)
        else:
            aggregated[k] = samples[0][k]

    return aggregated, samples

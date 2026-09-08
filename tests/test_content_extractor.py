from pathlib import Path

import pytest

from src.extractors.base import ExtractorDependencyError
from src.extractors.content import ContentJudgeExtractor
from src.ir.schema import IR

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ir"


class FakeApiBackend:
    name = "fake.api"

    def __init__(self, response: str):
        self._response = response
        self.calls = 0

    def complete(self, system, user, schema=None, temperature=0.0) -> str:
        self.calls += 1
        return self._response


class FakeLocalBackend:
    name = "local.fake-stub"  # self_consistency_median 분기 조건("local." 접두사) 테스트용

    def __init__(self, responses: list[str]):
        self._responses = list(responses)
        self.calls = 0

    def complete(self, system, user, schema=None, temperature=0.0) -> str:
        self.calls += 1
        return self._responses.pop(0)


def _load(fixture_id: str) -> IR:
    return IR.model_validate_json((FIXTURE_DIR / f"{fixture_id}.json").read_text())


def test_api_backend_calls_once_no_self_consistency():
    backend = FakeApiBackend('{"task_completion": 0.7, "elaboration": 0.5, "coherence": 0.6}')
    result = ContentJudgeExtractor(backend).extract(_load("p_narr_04"))

    assert backend.calls == 1  # api.* 백엔드는 self-consistency 안 씀
    assert result == {
        "content.task_completion": 0.7,
        "content.elaboration": 0.5,
        "content.coherence": 0.6,
    }


def test_local_backend_applies_self_consistency_median():
    backend = FakeLocalBackend(
        [
            '{"task_completion": 0.6, "elaboration": 0.5, "coherence": 0.5}',
            '{"task_completion": 0.9, "elaboration": 0.5, "coherence": 0.5}',
            '{"task_completion": 0.7, "elaboration": 0.5, "coherence": 0.5}',
        ]
    )
    result = ContentJudgeExtractor(backend).extract(_load("p_narr_04"))

    assert backend.calls == 3  # local.* 백엔드는 3회 self-consistency
    assert result["content.task_completion"] == 0.7  # median(0.6, 0.9, 0.7)


def test_result_has_no_string_provenance_mixed_in():
    """§4.1: 반환은 네임스페이스 평평한 float만 — judge_backend를 여기 섞지 않는다."""
    backend = FakeApiBackend('{"task_completion": 0.7, "elaboration": 0.5, "coherence": 0.6}')
    result = ContentJudgeExtractor(backend).extract(_load("p_narr_04"))
    assert all(isinstance(v, float) for v in result.values())
    assert "judge_backend" not in result

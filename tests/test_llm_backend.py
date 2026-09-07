"""M3 LLM 백엔드 테스트. 실제 모델/네트워크 호출 없이 FakeBackend로 검증한다 —
AnthropicBackend 실호출은 scripts/spike_test_exaone_bnb.py처럼 별도 수동 확인으로 대체
(이미 2026-09-04에 HTTP 200으로 키 유효성 확인, 2026-09-07에 EXAONE 로컬 로드+생성 확인됨)."""
import pytest

from src.llm.api_anthropic import AnthropicBackend
from src.llm.backend import (
    LLMParseError,
    attach_provenance,
    parse_json_response,
    self_consistency_median,
)
from src.llm.factory import load_llm_backend
from src.llm.local_exaone import ExaoneLocalBackend


class FakeBackend:
    """LLMBackend Protocol을 만족하는 테스트용 스텁 — 미리 정해준 응답을 순서대로 돌려준다."""

    name = "fake.stub"

    def __init__(self, responses: list[str]):
        self._responses = list(responses)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system, user, schema=None, temperature=0.0) -> str:
        self.calls.append((system, user))
        return self._responses.pop(0)


# --- parse_json_response ---

def test_parse_json_response_plain():
    assert parse_json_response('{"a": 1}') == {"a": 1}


def test_parse_json_response_extracts_from_prose():
    text = 'Sure, here you go:\n```json\n{"a": 1, "b": 2}\n```\nHope that helps!'
    assert parse_json_response(text) == {"a": 1, "b": 2}


def test_parse_json_response_invalid_raises():
    with pytest.raises(LLMParseError):
        parse_json_response("this is not json at all")


def test_parse_json_response_schema_violation_raises():
    schema = {"type": "object", "required": ["score"], "properties": {"score": {"type": "number"}}}
    with pytest.raises(LLMParseError):
        parse_json_response('{"wrong_key": 1}', schema=schema)


def test_parse_json_response_schema_ok():
    schema = {"type": "object", "required": ["score"], "properties": {"score": {"type": "number"}}}
    assert parse_json_response('{"score": 0.8}', schema=schema) == {"score": 0.8}


# --- self_consistency_median ---

def test_self_consistency_median_numeric_fields():
    backend = FakeBackend(
        [
            '{"task_completion": 0.6, "note": "a"}',
            '{"task_completion": 0.9, "note": "a"}',
            '{"task_completion": 0.7, "note": "a"}',
        ]
    )
    result, samples = self_consistency_median(backend, "sys", "user")
    assert result["task_completion"] == 0.7  # median(0.6, 0.9, 0.7)
    assert result["note"] == "a"  # 비숫자 필드는 첫 샘플
    assert len(samples) == 3
    assert len(backend.calls) == 3


def test_self_consistency_median_respects_n():
    backend = FakeBackend(['{"x": 1}', '{"x": 2}', '{"x": 3}', '{"x": 4}', '{"x": 5}'])
    result, samples = self_consistency_median(backend, "sys", "user", n=5)
    assert result["x"] == 3
    assert len(samples) == 5


# --- attach_provenance ---

def test_attach_provenance():
    backend = FakeBackend([])
    result = attach_provenance({"score": 0.8}, backend)
    assert result == {"score": 0.8, "judge_backend": "fake.stub"}


# --- Protocol 준수 ---

def test_anthropic_backend_satisfies_protocol():
    assert AnthropicBackend.name == "api.anthropic"


def test_anthropic_backend_requires_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        AnthropicBackend()


def test_anthropic_backend_constructs_with_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake-for-test")
    backend = AnthropicBackend()
    assert backend.name == "api.anthropic"


def test_exaone_backend_is_lazy():
    """생성만으로는 모델을 로드하지 않아야 한다 (무거운 로드는 첫 complete() 호출 때만)."""
    backend = ExaoneLocalBackend()
    assert backend.name == "local.exaone-3.5-7.8b-q4"
    assert backend._model is None


# --- factory ---

def test_factory_unknown_backend_raises():
    with pytest.raises(ValueError):
        load_llm_backend({"backend": "not_a_real_backend"})


def test_factory_api_backend(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake-for-test")
    backend = load_llm_backend({"backend": "api", "api": {"provider": "anthropic"}})
    assert backend.name == "api.anthropic"


def test_factory_local_backend():
    backend = load_llm_backend({"backend": "local"})
    assert backend.name == "local.exaone-3.5-7.8b-q4"

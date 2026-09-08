"""M5 채점 체인 통합 테스트. content judge는 FakeBackend로 대체 — 실제 API 호출은
scripts/practice.py를 통해 별도로 확인한다(2026-09-08 라이브 확인됨)."""
from pathlib import Path

import pytest

from src.ir.schema import IR
from src.scoring.calibrate import IdentityCalibrator
from src.scoring.pipeline import load_rubric, score_response

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ir"


class FakeBackend:
    name = "fake.stub"

    def __init__(self, response: str):
        self._response = response

    def complete(self, system, user, schema=None, temperature=0.0) -> str:
        return self._response


def _load(fixture_id: str) -> IR:
    return IR.model_validate_json((FIXTURE_DIR / f"{fixture_id}.json").read_text())


def test_score_response_without_backend_skips_content():
    ir = _load("p_narr_04")
    result = score_response(ir, llm_backend=None)

    assert result["gate"] in ("PASS", "DEGRADED")
    assert "content" in result["missing_dims"]
    assert "content" not in result["dims"]
    assert "discourse_range" in result["dims"]
    assert "fluency" in result["dims"]
    assert result["overall"] is not None  # 남은 두 차원으로 재정규화됨
    assert result["provenance"]["judge_backend"] is None


def test_score_response_with_backend_includes_content():
    ir = _load("p_narr_04")
    backend = FakeBackend('{"task_completion": 0.8, "elaboration": 0.6, "coherence": 0.7}')
    result = score_response(ir, llm_backend=backend)

    assert result["missing_dims"] == []
    assert result["dims"]["content"] == pytest.approx((0.8 + 0.6 + 0.7) / 3)
    assert result["provenance"]["judge_backend"] == "fake.stub"
    assert 0.0 <= result["overall"] <= 1.0


def test_score_response_fail_gate_returns_no_dims():
    ir = _load("p_intro_01")
    rubric = load_rubric()
    rubric = {**rubric, "validity": {**rubric["validity"], "min_duration_sec": 9999}}

    result = score_response(ir, rubric=rubric, llm_backend=None)
    assert result["gate"] == "FAIL"
    assert result["dims"] is None
    assert result["overall"] is None


def test_calibrator_provenance_recorded():
    ir = _load("p_narr_04")
    result = score_response(ir, llm_backend=None, calibrator=IdentityCalibrator())
    assert result["provenance"]["calibrator"] == "identity"
    assert result["provenance"]["rubric_id"] == "opic_ih_v1"


def test_weights_sum_to_one_in_default_rubric():
    rubric = load_rubric()
    assert sum(d["weight"] for d in rubric["dimensions"]) == pytest.approx(1.0)

"""M5 유효성 게이트 테스트."""
from pathlib import Path

import pytest

from src.ir.schema import IR
from src.scoring.gate import evaluate
from src.scoring.pipeline import load_rubric

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ir"
VALIDITY = load_rubric()["validity"]


def _load(fixture_id: str) -> IR:
    return IR.model_validate_json((FIXTURE_DIR / f"{fixture_id}.json").read_text())


@pytest.mark.parametrize("fixture_id", ["p_narr_04", "p_rp_09"])
def test_normal_fixtures_pass_or_degrade_not_fail(fixture_id):
    result = evaluate(_load(fixture_id), VALIDITY)
    assert result.status in ("PASS", "DEGRADED")


def test_p_intro_01_correctly_fails_min_tokens():
    """p_intro_01은 단어 13개뿐인 알려진 저품질 녹음(M0/M4에서부터 반복 확인) —
    min_tokens=30을 못 넘어 게이트가 정확히 FAIL을 내야 한다."""
    result = evaluate(_load("p_intro_01"), VALIDITY)
    assert result.status == "FAIL"
    assert any("n_tokens" in r for r in result.reasons)


def test_fail_on_short_duration():
    ir = _load("p_intro_01")
    short_validity = {**VALIDITY, "min_duration_sec": 9999}
    result = evaluate(ir, short_validity)
    assert result.status == "FAIL"
    assert any("duration_sec" in r for r in result.reasons)


def test_fail_on_low_confidence():
    ir = _load("p_intro_01")
    strict_validity = {**VALIDITY, "min_asr_conf": 0.999}
    result = evaluate(ir, strict_validity)
    assert result.status == "FAIL"


def test_degraded_on_low_snr(monkeypatch):
    ir = _load("p_narr_04")
    low_snr_ir = ir.model_copy(update={"audio": ir.audio.model_copy(update={"snr_db": 5.0})})
    result = evaluate(low_snr_ir, VALIDITY)
    assert result.status == "DEGRADED"
    assert any("snr_db" in r for r in result.reasons)

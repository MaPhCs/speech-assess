"""M2 유창성 추출기 테스트. 오디오/GPU 없이 실행 가능 (합성 토큰 + M1 fixture 재사용)."""
from pathlib import Path

import pytest

from src.extractors.base import ExtractorDependencyError
from src.extractors.fluency import (
    FluencyTemporalExtractor,
    compute_articulation_rate,
    compute_filler_per_min,
    compute_mlr_sec,
    compute_pause_rate,
)
from src.ir.schema import IR, Pause, Token

FIXTURE_IDS = ["p_intro_01", "p_narr_04", "p_rp_09"]
FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ir"


def _token(i, t0, t1, is_filler=False) -> Token:
    return Token(i=i, text=f"w{i}", t0=t0, t1=t1, conf=0.9, is_filler=is_filler)


# 손으로 계산 가능한 합성 시나리오:
#   A[0.0-1.0] B[1.05-2.0] <쉼 0.3s> C(필러)[2.3-3.0] <쉼 0.5s> D[3.5-4.0]
# A-B 사이 0.05s 갭은 임계값(0.25s) 미만이라 쉼으로 기록되지 않음 (같은 run에 남음).
SYNTH_TOKENS = (
    _token(0, 0.0, 1.0),
    _token(1, 1.05, 2.0),
    _token(2, 2.3, 3.0, is_filler=True),
    _token(3, 3.5, 4.0),
)
SYNTH_PAUSES = (
    Pause(t0=2.0, t1=2.3, dur=0.3, loc="intra_clause"),
    Pause(t0=3.0, t1=3.5, dur=0.5, loc="intra_clause"),
)


def test_mlr_sec_synthetic():
    # runs = (0.0,2.0)=2.0s, (2.3,3.0)=0.7s, (3.5,4.0)=0.5s → 평균 3.2/3
    assert compute_mlr_sec(SYNTH_TOKENS, SYNTH_PAUSES) == pytest.approx(3.2 / 3)


def test_filler_per_min_synthetic():
    # speaking_span = 4.0 - 0.0 = 4.0s, 필러 1개 → 1 / (4/60) = 15.0
    assert compute_filler_per_min(SYNTH_TOKENS, speaking_span_sec=4.0) == pytest.approx(15.0)


def test_pause_rate_synthetic():
    # 쉼 시간 합 0.8s / speaking_span 4.0s = 0.2
    assert compute_pause_rate(SYNTH_PAUSES, speaking_span_sec=4.0) == pytest.approx(0.2)


def test_articulation_rate_synthetic():
    # articulation_time = 4.0 - 0.8 = 3.2s, 토큰 4개(필러 포함) → 4/3.2 = 1.25
    assert compute_articulation_rate(
        SYNTH_TOKENS, SYNTH_PAUSES, speaking_span_sec=4.0
    ) == pytest.approx(1.25)


def test_no_pauses_is_single_run():
    tokens = (_token(0, 0.0, 1.0), _token(1, 1.1, 2.0))
    assert compute_mlr_sec(tokens, pauses=()) == pytest.approx(2.0)  # 전체가 한 run
    assert compute_pause_rate((), speaking_span_sec=2.0) == 0.0


def test_extractor_satisfies_protocol():
    ext = FluencyTemporalExtractor()
    assert ext.name == "fluency.temporal"
    assert ext.requires == {"tokens", "pauses"}
    assert ext.lang_scope == "*"


def test_extractor_explicit_failure_on_empty_tokens():
    """조용한 0 금지 (anti-goal §8-2) — tokens가 비면 예외를 던져야 한다."""
    ir_dict = _minimal_ir_dict(tokens=())
    ir = IR.model_validate(ir_dict)
    with pytest.raises(ExtractorDependencyError):
        FluencyTemporalExtractor().extract(ir)


@pytest.mark.parametrize("fixture_id", FIXTURE_IDS)
def test_extractor_on_m1_fixtures_returns_sane_values(fixture_id):
    """실제 M1 fixture로 회귀 감시 — 정확한 값이 아니라 물리적으로 말이 되는 범위만 확인."""
    ir = IR.model_validate_json((FIXTURE_DIR / f"{fixture_id}.json").read_text())
    result = FluencyTemporalExtractor().extract(ir)

    assert set(result.keys()) == {
        "fluency.mlr_sec",
        "fluency.filler_per_min",
        "fluency.pause_rate",
        "fluency.articulation_rate",
    }
    for k, v in result.items():
        assert v == v, f"{k} is NaN"  # NaN != NaN
        assert v >= 0, f"{k} = {v} (음수 나옴)"
    assert 0.0 <= result["fluency.pause_rate"] <= 1.0
    assert result["fluency.articulation_rate"] < 20  # 초당 20단어는 물리적으로 비정상


def _minimal_ir_dict(tokens: tuple) -> dict:
    return {
        "ir_version": "1.0",
        "response_id": "r_empty",
        "created_at": "2026-09-07T00:00:00+09:00",
        "lang": "en-US",
        "prompt": {"id": "p_x", "text": "hi", "task_type": "t", "target_level": "IH"},
        "audio": {
            "path": "a.wav", "sha256": "x" * 64, "duration_sec": 1.0,
            "sr": 48000, "snr_db": 20.0, "clipping_ratio": 0.0,
        },
        "asr": {"engine": "whisperx-large-v3", "align": "wav2vec2-en", "mean_conf": 0.9},
        "tokens": tokens,
        "pauses": (),
        "frames": {
            "step": 0.01, "store": "sidecar", "path": "f.npz", "sha256": "y" * 64,
            "arrays": ("f0_hz", "voiced", "intensity_db"),
        },
        "units_adapter": "as_unit_en_v0_prelim",
        "units": (),
        "speaker_ref": {"f0_median_hz": 110.0, "f0_iqr_st": 3.0, "src": "self_session"},
    }

"""M7 운율 추출기 테스트. 합성 프레임 배열(정확한 값) + M1 fixture(정성적 범위)."""
from pathlib import Path

import numpy as np
import pytest

from src.extractors.base import ExtractorDependencyError
from src.extractors.prosody import (
    ProsodyExtractor,
    compute_f0_range_st,
    compute_falling_terminal_ratio,
    compute_intensity_variability,
)
from src.ir.schema import IR, Unit

FIXTURE_IDS = ["p_intro_01", "p_narr_04", "p_rp_09"]
FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _unit(t0, t1) -> Unit:
    return Unit(id="u", type="AS-unit", t0=t0, t1=t1, token_range=(0, 1), clauses=1, tense=("present",))


# --- compute_f0_range_st ---

def test_f0_range_st_matches_percentile_formula():
    f0 = np.array([100.0] * 9 + [200.0])
    voiced = np.ones_like(f0, dtype=bool)
    result = compute_f0_range_st(f0, voiced, speaker_median_hz=100.0)

    st = 12.0 * np.log2(f0 / 100.0)
    expected = float(np.percentile(st, 90) - np.percentile(st, 10))
    assert result == pytest.approx(expected)


def test_f0_range_st_zero_when_flat():
    f0 = np.array([120.0] * 10)
    voiced = np.ones_like(f0, dtype=bool)
    assert compute_f0_range_st(f0, voiced, speaker_median_hz=120.0) == pytest.approx(0.0)


def test_f0_range_st_ignores_unvoiced():
    f0 = np.array([100.0, 999.0, 100.0])  # 가운데는 무성이라 무시돼야 함
    voiced = np.array([True, False, True])
    assert compute_f0_range_st(f0, voiced, speaker_median_hz=100.0) == pytest.approx(0.0)


def test_f0_range_st_raises_on_no_voiced():
    f0 = np.array([100.0, 100.0])
    voiced = np.array([False, False])
    with pytest.raises(ExtractorDependencyError):
        compute_f0_range_st(f0, voiced, speaker_median_hz=100.0)


# --- compute_falling_terminal_ratio ---

def test_falling_terminal_ratio_mixed():
    step = 0.1
    # unit1 [0.0, 1.0]: 하강 추세 전체
    # unit2 [1.1, 2.1]: 상승 추세 전체 (프레임 인덱스 겹치지 않게 gap)
    n = 22
    f0 = np.zeros(n)
    f0[0:11] = np.linspace(200, 100, 11)  # 인덱스 0~10, 하강
    f0[11:22] = np.linspace(100, 200, 11)  # 인덱스 11~21, 상승
    voiced = np.ones(n, dtype=bool)
    units = (_unit(0.0, 1.0), _unit(1.1, 2.1))

    ratio = compute_falling_terminal_ratio(f0, voiced, step, units)
    assert ratio == pytest.approx(0.5)


def test_falling_terminal_ratio_all_falling():
    step = 0.1
    f0 = np.linspace(200, 50, 20)
    voiced = np.ones(20, dtype=bool)
    units = (_unit(0.0, 0.9), _unit(1.0, 1.9))
    assert compute_falling_terminal_ratio(f0, voiced, step, units) == pytest.approx(1.0)


def test_falling_terminal_ratio_raises_when_no_voiced_terminal():
    step = 0.1
    f0 = np.array([150.0] * 10)
    voiced = np.zeros(10, dtype=bool)  # 전부 무성
    units = (_unit(0.0, 0.9),)
    with pytest.raises(ExtractorDependencyError):
        compute_falling_terminal_ratio(f0, voiced, step, units)


# --- compute_intensity_variability ---

def test_intensity_variability_zero_when_flat():
    intensity = np.array([60.0] * 10)
    voiced = np.ones(10, dtype=bool)
    assert compute_intensity_variability(intensity, voiced) == pytest.approx(0.0)


def test_intensity_variability_matches_std():
    intensity = np.array([50.0, 60.0, 70.0, 80.0])
    voiced = np.ones(4, dtype=bool)
    assert compute_intensity_variability(intensity, voiced) == pytest.approx(float(np.std(intensity)))


# --- Protocol / 명시적 실패 ---

def test_extractor_satisfies_protocol():
    ext = ProsodyExtractor()
    assert ext.name == "prosody.f0_intensity"
    assert ext.requires == {"frames", "units", "speaker_ref"}


def test_extractor_raises_on_empty_units():
    ir = IR.model_validate_json((FIXTURE_DIR / "ir" / "p_narr_04.json").read_text())
    ir_no_units = ir.model_copy(update={"units": ()})
    with pytest.raises(ExtractorDependencyError):
        ProsodyExtractor().extract(ir_no_units)


def test_extractor_raises_on_missing_frames_file():
    ir = IR.model_validate_json((FIXTURE_DIR / "ir" / "p_narr_04.json").read_text())
    ir_bad_path = ir.model_copy(
        update={"frames": ir.frames.model_copy(update={"path": "/nonexistent/x.npz"})}
    )
    with pytest.raises(ExtractorDependencyError):
        ProsodyExtractor().extract(ir_bad_path)


# --- fixture 3건 정성적 확인 ---

@pytest.mark.parametrize("fixture_id", FIXTURE_IDS)
def test_extractor_on_m1_fixtures_returns_sane_values(fixture_id):
    ir = IR.model_validate_json((FIXTURE_DIR / "ir" / f"{fixture_id}.json").read_text())
    result = ProsodyExtractor().extract(ir)

    assert set(result.keys()) == {
        "prosody.f0_range_st",
        "prosody.falling_terminal_ratio",
        "prosody.intensity_variability",
    }
    assert result["prosody.f0_range_st"] >= 0
    assert 0.0 <= result["prosody.falling_terminal_ratio"] <= 1.0
    assert result["prosody.intensity_variability"] >= 0
    assert result["prosody.f0_range_st"] < 24  # 2옥타브 이상 변동은 물리적으로 비정상

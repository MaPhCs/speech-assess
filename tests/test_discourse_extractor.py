"""M4 담화 추출기 테스트. 오디오/GPU 없이 실행 가능(M1 fixture 재사용 + 합성 IR)."""
from pathlib import Path

import pytest

from src.extractors.base import ExtractorDependencyError
from src.extractors.discourse import DiscourseExtractor
from src.ir.schema import IR, Unit

FIXTURE_IDS = ["p_intro_01", "p_narr_04", "p_rp_09"]
FIXTURE_DIR = Path(__file__).parent / "fixtures" / "ir"


def _ir_with_units(units: tuple[Unit, ...], units_adapter: str = "as_unit_en_v0") -> IR:
    return IR.model_validate(
        {
            "ir_version": "1.0",
            "response_id": "r_test",
            "created_at": "2026-09-08T00:00:00+09:00",
            "lang": "en-US",
            "prompt": {"id": "p_x", "text": "hi", "task_type": "t", "target_level": "IH"},
            "audio": {
                "path": "a.wav", "sha256": "x" * 64, "duration_sec": 1.0,
                "sr": 48000, "snr_db": 20.0, "clipping_ratio": 0.0,
            },
            "asr": {"engine": "whisperx-large-v3", "align": "wav2vec2-en", "mean_conf": 0.9},
            "tokens": (
                {"i": 0, "text": "hi", "t0": 0.0, "t1": 0.3, "conf": 0.9, "is_filler": False},
            ),
            "pauses": (),
            "frames": {
                "step": 0.01, "store": "sidecar", "path": "f.npz", "sha256": "y" * 64,
                "arrays": ("f0_hz", "voiced", "intensity_db"),
            },
            "units_adapter": units_adapter,
            "units": units,
            "speaker_ref": {"f0_median_hz": 110.0, "f0_iqr_st": 3.0, "src": "self_session"},
        }
    )


def _unit(clauses: int, tense: tuple[str, ...]) -> Unit:
    return Unit(id="u", type="AS-unit", t0=0.0, t1=1.0, token_range=(0, 1), clauses=clauses, tense=tense)


def test_clauses_per_unit_average():
    ir = _ir_with_units((_unit(1, ()), _unit(3, ()), _unit(2, ())))
    result = DiscourseExtractor().extract(ir)
    assert result["discourse.clauses_per_unit"] == pytest.approx(2.0)  # (1+3+2)/3


def test_tense_coverage_counts_distinct_tenses_across_units():
    ir = _ir_with_units((_unit(1, ("past",)), _unit(1, ("present",)), _unit(1, ("past",))))
    result = DiscourseExtractor().extract(ir)
    assert result["discourse.tense_coverage"] == pytest.approx(2 / 3)  # 중복 제거 → {past, present}


def test_tense_coverage_all_three():
    ir = _ir_with_units((_unit(1, ("past", "present")), _unit(1, ("future",))))
    result = DiscourseExtractor().extract(ir)
    assert result["discourse.tense_coverage"] == pytest.approx(1.0)


def test_tense_coverage_zero_when_no_tense_detected():
    ir = _ir_with_units((_unit(0, ()), _unit(0, ())))
    result = DiscourseExtractor().extract(ir)
    assert result["discourse.tense_coverage"] == 0.0
    assert result["discourse.clauses_per_unit"] == 0.0


def test_rejects_non_real_units_adapter():
    ir = _ir_with_units((_unit(1, ("past",)),), units_adapter="as_unit_en_v0_prelim")
    with pytest.raises(ExtractorDependencyError):
        DiscourseExtractor().extract(ir)


def test_rejects_empty_units():
    ir = _ir_with_units(())
    with pytest.raises(ExtractorDependencyError):
        DiscourseExtractor().extract(ir)


@pytest.mark.parametrize("fixture_id", FIXTURE_IDS)
def test_extractor_on_m1_fixtures_returns_sane_values(fixture_id):
    ir = IR.model_validate_json((FIXTURE_DIR / f"{fixture_id}.json").read_text())
    result = DiscourseExtractor().extract(ir)

    assert set(result.keys()) == {"discourse.clauses_per_unit", "discourse.tense_coverage"}
    assert result["discourse.clauses_per_unit"] >= 0
    assert 0.0 <= result["discourse.tense_coverage"] <= 1.0

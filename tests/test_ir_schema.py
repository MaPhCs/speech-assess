"""M1 fixture 3건으로 IR 스키마 계약을 검증한다 — 오디오/GPU 없이 실행 가능 (CLAUDE.md §5)."""
from pathlib import Path

import numpy as np
import pytest

from src.ir.schema import IR

FIXTURE_DIR = Path(__file__).parent / "fixtures"
FIXTURE_IDS = ["p_intro_01", "p_narr_04", "p_rp_09"]


@pytest.fixture(params=FIXTURE_IDS)
def ir(request) -> IR:
    path = FIXTURE_DIR / "ir" / f"{request.param}.json"
    return IR.model_validate_json(path.read_text())


def test_fixture_loads_and_validates(ir: IR):
    assert ir.ir_version == "1.0"
    assert len(ir.tokens) > 0
    assert len(ir.units) > 0


def test_ir_is_frozen(ir: IR):
    with pytest.raises(Exception):
        ir.response_id = "changed"
    with pytest.raises(Exception):
        ir.audio.snr_db = 999.0


def test_tokens_are_immutable_tuple(ir: IR):
    assert isinstance(ir.tokens, tuple)
    with pytest.raises(AttributeError):
        ir.tokens.append(ir.tokens[0])


def test_units_cover_disjoint_token_ranges(ir: IR):
    """R3 자기완결성: token_range는 반개구간이고, 유닛끼리 토큰을 이중으로 먹지 않아야 한다."""
    ranges = sorted(u.token_range for u in ir.units)
    for (s0, e0), (s1, e1) in zip(ranges, ranges[1:]):
        assert e0 <= s1, f"유닛 token_range가 겹침: [{s0},{e0}) vs [{s1},{e1})"


def test_pauses_loc_is_known_value(ir: IR):
    for p in ir.pauses:
        assert p.loc in ("inter_clause", "intra_clause", "unknown")


def test_speaker_ref_self_session(ir: IR):
    # M1 fixture는 전부 baseline_2026-09-04의 첫 세션에서 나왔으므로 콜드스타트 규칙상 self_session
    assert ir.speaker_ref.src == "self_session"


def test_frames_sidecar_exists_and_matches_hash(ir: IR):
    import hashlib

    sidecar = Path(ir.frames.path)
    assert sidecar.exists(), f"frames 사이드카가 없음: {sidecar}"
    h = hashlib.sha256(sidecar.read_bytes()).hexdigest()
    assert h == ir.frames.sha256

    data = np.load(sidecar)
    assert set(data.files) == set(ir.frames.arrays)
    n = len(data["f0_hz"])
    assert len(data["voiced"]) == n
    assert len(data["intensity_db"]) == n


def test_units_adapter_is_real_v0(ir: IR):
    # M4에서 잠정본(as_unit_en_v0_prelim)을 실 구현으로 교체 (CLAUDE.md §10, 2026-09-08)
    assert ir.units_adapter == "as_unit_en_v0"

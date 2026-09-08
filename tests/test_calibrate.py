import json
from pathlib import Path

import pytest

from src.scoring.calibrate import IdentityCalibrator, RidgeCalibrator, load_calibrator


def _write_ridge_file(tmp_path: Path, dims: dict) -> Path:
    path = tmp_path / "ridge.json"
    path.write_text(json.dumps({"provenance": "ridge@test,n=30,r=0.44", "dimensions": dims}))
    return path


def test_ridge_calibrator_applies_linear_map(tmp_path):
    path = _write_ridge_file(tmp_path, {"discourse_range": {"slope": 2.0, "intercept": 0.1}})
    cal = RidgeCalibrator(path)

    result = cal.apply({"discourse_range": 0.3}, ir=None)
    assert result["discourse_range"] == pytest.approx(2.0 * 0.3 + 0.1)


def test_ridge_calibrator_clamps_0_1(tmp_path):
    path = _write_ridge_file(tmp_path, {"fluency": {"slope": 5.0, "intercept": 0.0}})
    cal = RidgeCalibrator(path)

    result = cal.apply({"fluency": 0.9}, ir=None)  # 5*0.9=4.5, 클램프 안 하면 1을 넘음
    assert result["fluency"] == 1.0


def test_ridge_calibrator_warns_on_out_of_range_input(tmp_path, capsys):
    dims = {"discourse_range": {"slope": 1.0, "intercept": 0.0, "raw_range": [0.5, 0.9]}}
    cal = RidgeCalibrator(_write_ridge_file(tmp_path, dims))

    cal.apply({"discourse_range": 0.1}, ir=None)  # 0.5보다 작음 -> 경고
    assert "범위" in capsys.readouterr().err

    cal.apply({"discourse_range": 0.7}, ir=None)  # 범위 안 -> 경고 없음
    assert capsys.readouterr().err == ""


def test_ridge_calibrator_passes_through_unknown_dim(tmp_path):
    """content처럼 계수가 없는 차원은 그대로 통과 (identity 폴백)."""
    path = _write_ridge_file(tmp_path, {"discourse_range": {"slope": 1.0, "intercept": 0.0}})
    cal = RidgeCalibrator(path)

    result = cal.apply({"discourse_range": 0.5, "content": 0.7}, ir=None)
    assert result["content"] == 0.7


def test_load_calibrator_falls_back_to_identity_when_missing(tmp_path):
    missing = tmp_path / "does_not_exist.json"
    cal = load_calibrator(missing)
    assert isinstance(cal, IdentityCalibrator)
    assert cal.provenance() == "identity"


def test_load_calibrator_uses_ridge_when_present(tmp_path):
    path = _write_ridge_file(tmp_path, {"discourse_range": {"slope": 1.0, "intercept": 0.0}})
    cal = load_calibrator(path)
    assert isinstance(cal, RidgeCalibrator)
    assert cal.provenance() == "ridge@test,n=30,r=0.44"

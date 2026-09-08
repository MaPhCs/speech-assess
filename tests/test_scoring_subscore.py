import pytest

from src.scoring.subscore import normalize


def test_normalize_clamps_to_0_1():
    assert normalize(-5, lo=0, hi=10, dir="up") == 0.0
    assert normalize(15, lo=0, hi=10, dir="up") == 1.0
    assert normalize(5, lo=0, hi=10, dir="up") == pytest.approx(0.5)


def test_normalize_dir_down_inverts():
    assert normalize(2, lo=2, hi=14, dir="down") == pytest.approx(1.0)  # 최솟값 → 최고점
    assert normalize(14, lo=2, hi=14, dir="down") == pytest.approx(0.0)  # 최댓값 → 최저점

"""④ 보정 (CLAUDE.md §4.5). 기본값 Identity — 라벨 확보 전(M6 전) 회귀 구현 금지(anti-goal §8-3).
M6에서 라벨(S&I SLA 마크)을 확보했으니 M8은 RidgeCalibrator를 추가한다.

RidgeCalibrator 설계: 차원마다 **독립적인 1차원 ridge 회귀**를 쓴다
(raw_dim_score -> mark_normalized). 이유:
  - Calibrator.apply()의 계약이 dims와 같은 키의 dict를 돌려줘야 해서, 차원별로
    입출력이 1:1인 구조가 자연스럽다
  - N=30(§10 결정 로그, 2026-09-08)인데 다차원 회귀를 하나로 합치면 과적합 위험이
    커진다 — 차원마다 독립된 1피처 회귀는 이 표본 크기에서 훨씬 안정적이다
  - §4.3 규칙("judge 백엔드 교체 시 calibrator를 identity로 강등")과도 맞음 — content
    차원은 이번 학습 데이터에 없어서(SLA 마크 학습셋에 LLM judge를 안 돌림) 계수가
    없고, RidgeCalibrator.apply()는 계수 없는 차원을 그냥 통과시킨다(identity 폴백).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Protocol

from src.ir.schema import IR

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RIDGE_PATH = REPO_ROOT / "configs" / "calibration" / "ridge_opic_ih_v1.json"


class Calibrator(Protocol):
    def apply(self, dims: dict[str, float], ir: IR) -> dict[str, float]: ...
    def provenance(self) -> str: ...


class IdentityCalibrator:
    def apply(self, dims: dict[str, float], ir: IR) -> dict[str, float]:
        return dict(dims)

    def provenance(self) -> str:
        return "identity"


class RidgeCalibrator:
    """차원별 1차원 ridge 회귀 계수를 JSON에서 읽어 적용한다.
    계수 학습은 scripts/train_ridge_calibrator.py가 한다(이 클래스는 학습 안 함,
    적용만 — sklearn을 런타임에 안 끌고 오게).

    한계(2026-09-08, 실측으로 확인 — raw_range 경고로는 못 잡는 문제):
    학습 데이터(S&I dev-P1, 마크 2.0~5.0)에 우리 baseline(IL 수준, 이론상 그보다
    낮음) 같은 화자가 아예 없다. normalize()가 원점수를 어차피 [0,1]로 클램프해서
    입력 자체는 항상 "범위 안"으로 보이지만, 그 클램프된 0 근처 값이 실제로 IL
    화자에게 뭘 의미하는지는 이 회귀가 한 번도 본 적 없는 외삽 영역이다 — 즉
    "숫자 범위 밖"이 아니라 "학습 집단에 없던 하위 모집단"이라는, raw_range 체크로는
    못 잡는 종류의 위험. 표본을 낮은 점수대까지 넓히기 전엔 IL 수준 화자의 절대
    종합점수를 곧이곧대로 믿지 말 것.
    """

    def __init__(self, path: Path | None = None) -> None:
        path = path or DEFAULT_RIDGE_PATH
        data = json.loads(path.read_text())
        self._coeffs: dict[str, dict[str, float]] = data["dimensions"]  # {dim_id: {slope, intercept}}
        self._provenance_str = data["provenance"]

    def apply(self, dims: dict[str, float], ir: IR) -> dict[str, float]:
        out = {}
        for dim_id, raw in dims.items():
            if dim_id not in self._coeffs:
                out[dim_id] = raw  # 계수 없는 차원(예: content)은 identity 폴백
                continue
            c = self._coeffs[dim_id]
            lo, hi = c.get("raw_range", (None, None))
            if lo is not None and not (lo <= raw <= hi):
                # 학습 데이터 범위 밖 외삽 — 선형 모델이라 조용히 틀린 값을 낼 수 있음.
                # 실측(2026-09-08): normalize()가 이미 [0,1]로 클램프해서 나온 raw_range가
                # 지금 30명 표본에선 우연히 [0,1] 전체를 덮어버려(양끝 다 클램프에 걸린
                # 제출자가 있었음) 이 경고가 사실상 안 뜬다. 그래도 남겨두는 이유: 나중에
                # feature/lo-hi가 바뀌어 raw_range가 좁아지면 이 체크가 의미를 갖게 됨.
                # 더 근본적인 한계는 따로 있음 — 아래 docstring 참고.
                print(
                    f"[RidgeCalibrator] 경고: {dim_id} 원점수 {raw:.3f}가 학습 범위"
                    f" [{lo:.3f}, {hi:.3f}] 밖 — 외삽값이라 신뢰도 낮음",
                    file=sys.stderr,
                )
            calibrated = c["slope"] * raw + c["intercept"]
            out[dim_id] = max(0.0, min(1.0, calibrated))
        return out

    def provenance(self) -> str:
        return self._provenance_str


def load_calibrator(ridge_path: Path | None = None) -> "Calibrator":
    """ridge 계수 파일이 있으면 RidgeCalibrator, 없으면 IdentityCalibrator로 폴백."""
    path = ridge_path or DEFAULT_RIDGE_PATH
    if path.exists():
        return RidgeCalibrator(path)
    return IdentityCalibrator()

"""운율(prosody) 추출기 — M7. `ir.frames`(npz 사이드카)를 실제로 소비하는 첫 추출기.

세 지표의 정의 (CLAUDE.md §7엔 이름만 있고 공식은 없어 M7에서 확정 — fluency/discourse와
같은 패턴으로 docstring에 근거를 적는다):

  - f0_range_st: 유성 구간 F0를 화자 자신의 f0_median_hz 기준 반음(semitone)으로 변환한 뒤
    10~90 백분위 범위. "speaker_ref 정규화 적용"(§7)을 반음 변환 자체로 구현 — 절대 음높이가
    다른 화자끼리도 비교 가능. 극단치에 덜 민감하도록 min-max 대신 10-90 percentile 사용.
  - falling_terminal_ratio: 각 AS-unit(`ir.units`) 끝부분 유성 구간의 F0 기울기가 하강인
    비율. 평서문을 하강조로 끝내는지가 원어민다운 종결 운율의 핵심 신호(§1 맥락상 "회피"와
    별개로 전달력을 보는 지표) — 상승조로 끝나면 미완결/불확실하게 들림.
  - intensity_variability: 유성 구간 intensity_db의 표준편차. 강도 자체(레벨)가 아니라
    변동성 — 평탄한 음량으로만 말하면(단조로움) 낮게, 강세를 살려 말하면 높게 나옴.
    F0 range와 같은 "표현력" 축으로 묶이도록 레벨이 아니라 변동성을 선택.

frame 인덱스→시간 매핑은 `t ≈ i * ir.frames.step`로 근사한다 (Parselmouth 프레임 중심
시각의 정확한 오프셋은 저장 안 해둠 — M1에서 이미 pitch/intensity 배열 길이를 min으로
truncate하는 수준의 정밀도만 보장하므로 이 근사와 일관됨).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from src.extractors.base import ExtractorDependencyError
from src.ir.schema import IR, Unit

TERMINAL_WINDOW_SEC = 0.3  # 유닛 끝에서 이 구간의 F0 기울기로 하강/비하강 판정


def compute_f0_range_st(f0_hz: np.ndarray, voiced: np.ndarray, speaker_median_hz: float) -> float:
    voiced_f0 = f0_hz[voiced]
    if voiced_f0.size == 0:
        raise ExtractorDependencyError("유성 구간이 없어 F0 range 계산 불가")
    st = 12.0 * np.log2(voiced_f0 / speaker_median_hz)
    return float(np.percentile(st, 90) - np.percentile(st, 10))


def compute_falling_terminal_ratio(
    f0_hz: np.ndarray, voiced: np.ndarray, step: float, units: tuple[Unit, ...]
) -> float:
    falling = 0
    counted = 0
    n_frames = len(f0_hz)
    for u in units:
        start_idx = max(0, int((u.t1 - TERMINAL_WINDOW_SEC) / step))
        end_idx = min(n_frames, int(u.t1 / step) + 1)
        if end_idx <= start_idx:
            continue
        window_voiced = voiced[start_idx:end_idx]
        window_f0 = f0_hz[start_idx:end_idx][window_voiced]
        if window_f0.size < 2:
            continue
        counted += 1
        # 선형회귀 기울기 부호로 하강/비하강 판정 (2점이면 사실상 direct 비교와 동일)
        xs = np.arange(window_f0.size)
        slope = np.polyfit(xs, window_f0, 1)[0]
        if slope < 0:
            falling += 1

    if counted == 0:
        raise ExtractorDependencyError(
            "유닛 종결부에서 유성 구간을 하나도 못 찾음 — falling_terminal_ratio 계산 불가"
        )
    return falling / counted


def compute_intensity_variability(intensity_db: np.ndarray, voiced: np.ndarray) -> float:
    voiced_intensity = intensity_db[voiced]
    if voiced_intensity.size == 0:
        raise ExtractorDependencyError("유성 구간이 없어 intensity_variability 계산 불가")
    return float(np.std(voiced_intensity))


class ProsodyExtractor:
    name = "prosody.f0_intensity"
    requires = {"frames", "units", "speaker_ref"}
    lang_scope = "*"  # F0/강도는 언어 무관 음향 지표

    def extract(self, ir: IR) -> dict[str, float]:
        if not ir.units:
            raise ExtractorDependencyError(f"{ir.response_id}: units가 비어있음")

        frames_path = Path(ir.frames.path)
        if not frames_path.exists():
            raise ExtractorDependencyError(f"{ir.response_id}: frames 사이드카 없음: {frames_path}")

        data = np.load(frames_path)
        f0_hz, voiced, intensity_db = data["f0_hz"], data["voiced"], data["intensity_db"]

        return {
            "prosody.f0_range_st": compute_f0_range_st(f0_hz, voiced, ir.speaker_ref.f0_median_hz),
            "prosody.falling_terminal_ratio": compute_falling_terminal_ratio(
                f0_hz, voiced, ir.frames.step, ir.units
            ),
            "prosody.intensity_variability": compute_intensity_variability(intensity_db, voiced),
        }

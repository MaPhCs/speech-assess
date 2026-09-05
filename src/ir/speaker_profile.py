"""speaker_ref 계산. IR-spec §10 콜드스타트 규칙: 첫 세션은 세션 전체로 계산(self_session),
10세션 누적 후 rolling_10_sessions.

M1 범위: `data/profiles/` 영속 저장소(다중 세션 롤링 집계)는 아직 만들지 않는다 — 실제로
쓰일 시점(매일 연습 루프, M5 이후)이 와야 필요해지는 기능이라 지금 만들면 추측성 코드가 된다.
대신 self_session 케이스를 명시적으로 지원: 같은 세션의 오디오 파일 목록을 받아 그 자리에서
집계한다. 다중 세션 rolling_10_sessions은 이 함수를 여러 세션에 걸쳐 호출하는 래퍼가 필요할 때
(M5+) 추가한다.

f0_iqr_st ("st" = semitone): 원점을 어디로 잡든 로그 변환 후의 IQR(사분위간 범위)은 바뀌지
않으므로, f0(Hz)를 12*log2(f0)로 반음 스케일로 옮긴 뒤 그 위에서 IQR을 구한다.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import parselmouth

from src.ir.audio_io import load_and_clean
from src.ir.schema import SpeakerRef


def _voiced_f0_hz(native_audio: np.ndarray, sr: int) -> np.ndarray:
    pitch = parselmouth.Sound(native_audio, sampling_frequency=sr).to_pitch()
    f0 = pitch.selected_array["frequency"]
    return f0[f0 > 0]


def compute_self_session_speaker_ref(session_audio_paths: list[Path]) -> SpeakerRef:
    all_voiced: list[np.ndarray] = []
    for p in session_audio_paths:
        cleaned = load_and_clean(p)
        all_voiced.append(_voiced_f0_hz(cleaned.native, cleaned.native_sr))

    voiced = np.concatenate(all_voiced) if all_voiced else np.array([])
    if voiced.size == 0:
        raise ValueError("세션 전체에 유성 구간이 하나도 없음 — speaker_ref 계산 불가 (조용한 0 금지)")

    f0_median_hz = float(np.median(voiced))
    st = 12.0 * np.log2(voiced)
    iqr_st = float(np.percentile(st, 75) - np.percentile(st, 25))

    return SpeakerRef(f0_median_hz=f0_median_hz, f0_iqr_st=iqr_st, src="self_session")

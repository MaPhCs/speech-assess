"""SNR/clipping 추정 — scripts/check_baseline.py와 동일한 방법으로 계산한다.

같은 값이 두 곳에서 서로 다른 알고리즘으로 나오면 session.md에 기록된 숫자와
IR 생성기가 만든 숫자가 어긋나는 혼란이 생기므로, 상수(VAD_MARGIN_DB 등)와 프레임 분리
방식을 그대로 맞춘다. check_baseline.py는 int16 정수 배열, 이쪽은 soundfile이 반환하는
[-1, 1] float32 배열이라 클리핑 임계값만 스케일을 맞춰 이식했다.
"""
from __future__ import annotations

import math

import numpy as np

VAD_MARGIN_DB = 10.0
CLIP_THRESH_FLOAT = 32700.0 / 32768.0  # check_baseline.py의 int16 임계값을 float 스케일로 환산
FRAME_MS = 20


def _db(v: float) -> float:
    return float("-inf") if v <= 0 else 20 * math.log10(v)


def _frame_rms(x: np.ndarray, sr: int, ms: int = FRAME_MS) -> np.ndarray:
    f = int(sr * ms / 1000)
    nf = len(x) // f
    if nf == 0:
        return np.array([])
    return np.sqrt(np.mean(x[: nf * f].reshape(nf, f) ** 2, axis=1))


def noise_floor_rms(roomtone_native: np.ndarray, sr: int) -> float:
    """roomtone(DC 제거된) 파형에서 노이즈 플로어 RMS를 구한다."""
    return float(np.median(_frame_rms(roomtone_native, sr)))


def estimate_noise_floor_from_response(native_audio: np.ndarray, sr: int) -> float:
    """roomtone 파일이 없을 때(M5 연습 루프처럼 매번 따로 녹음하기 어려운 경우)의 폴백 —
    응답 자체에서 가장 조용한 프레임들(하위 10%)을 노이즈 플로어로 근사한다.
    build_fixtures.py처럼 진짜 roomtone.wav가 있으면 그쪽이 더 정확하니 그걸 쓸 것."""
    fr = _frame_rms(native_audio, sr)
    if fr.size == 0:
        raise ValueError("프레임이 하나도 없음 — 노이즈 플로어 추정 불가")
    return float(np.percentile(fr, 10))


def estimate(native_audio: np.ndarray, sr: int, noise_floor: float) -> tuple[float, float, float]:
    """(snr_db, speech_activity_ratio, clipping_ratio) 반환."""
    fr = _frame_rms(native_audio, sr)
    thr = noise_floor * (10 ** (VAD_MARGIN_DB / 20.0))
    speech, silence = fr[fr >= thr], fr[fr < thr]

    speech_db = _db(float(np.sqrt(np.mean(speech**2)))) if speech.size else float("-inf")
    silence_db = _db(float(np.median(silence))) if silence.size else float("-inf")
    snr_db = speech_db - silence_db if (speech.size and silence.size) else float("nan")
    activity = float(speech.size) / max(fr.size, 1)

    clipping_ratio = float(np.count_nonzero(np.abs(native_audio) >= CLIP_THRESH_FLOAT)) / max(
        len(native_audio), 1
    )

    return snr_db, activity, clipping_ratio

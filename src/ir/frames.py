"""frames 사이드카(npz) 생성. IR-spec §2/§3: step=0.01s, voiced 마스크 필수.

Fable 5.1 M1 리뷰 §4(f): Praat의 pitch/intensity는 동일 time_step을 줘도 내부 윈도 길이
제약 때문에 배열 길이가 ±1프레임 어긋날 수 있다. 조용히 인덱스가 밀리게 두지 않고
(anti-goal §8-2), 최소 길이로 명시적으로 맞춘 뒤 그 사실을 반환값에 남긴다.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import parselmouth


@dataclass
class FramesResult:
    path: Path
    sha256: str
    step: float
    n_frames: int
    length_mismatch: bool  # True면 pitch/intensity 길이가 달라 min으로 truncate했음


def extract_and_save(native_audio: np.ndarray, native_sr: int, out_path: Path, step: float = 0.01) -> FramesResult:
    snd = parselmouth.Sound(native_audio, sampling_frequency=native_sr)

    pitch = snd.to_pitch(time_step=step)
    f0_hz = pitch.selected_array["frequency"]  # 0.0 = unvoiced
    voiced = f0_hz > 0

    intensity = snd.to_intensity(time_step=step)
    intensity_db = intensity.values[0]

    n = min(len(f0_hz), len(intensity_db))
    length_mismatch = len(f0_hz) != len(intensity_db)
    f0_hz = f0_hz[:n].astype(np.float32)
    voiced = voiced[:n]
    intensity_db = intensity_db[:n].astype(np.float32)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out_path, f0_hz=f0_hz, voiced=voiced, intensity_db=intensity_db)

    h = hashlib.sha256()
    with open(out_path, "rb") as f:
        h.update(f.read())

    return FramesResult(
        path=out_path,
        sha256=h.hexdigest(),
        step=step,
        n_frames=n,
        length_mismatch=length_mismatch,
    )

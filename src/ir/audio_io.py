"""
공유 오디오 전처리. CLAUDE.md §10 결정 로그(2026-09-05):

DC 오프셋 제거는 frames(Parselmouth) 계산 직전이 아니라 **캡처 직후, ASR과 frames 양쪽에
같은 정제된 파형을 공급하는 지점**에서 한 번 해야 한다. `whisperx.load_audio(path)`를 그대로
쓰면 내부 ffmpeg가 원본(DC 낀) 파일을 재로드해버려 이 수정이 무효화되므로, ASR 쪽도 이 모듈이
만든 배열을 직접 넘겨야 한다 (whisperx.load_audio는 쓰지 않는다).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
import torchaudio

ASR_SR = 16000  # WhisperX가 기대하는 샘플레이트


@dataclass
class CleanedAudio:
    native: np.ndarray  # DC 제거된 원본 샘플레이트 파형 (Parselmouth용, mono float32)
    native_sr: int
    asr_16k: np.ndarray  # ASR_SR로 리샘플된 파형 (WhisperX transcribe/align용, mono float32)
    raw_sha256: str  # 원본 파일 바이트의 sha256 (IR.audio.sha256, 캐시 키 입력)
    duration_sec: float


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_and_clean(path: Path) -> CleanedAudio:
    """원본 wav를 읽어 DC 오프셋을 제거하고, ASR용 16kHz 버전을 함께 만든다.

    DC 제거 = 평균값 차감 (CLAUDE.md §10: "고역통과 또는 평균 제거" 중 평균 제거 채택 —
    베이스라인 녹음의 DC가 세션 내내 거의 고정값(+114 LSB)이라 고역통과 없이도 충분함).
    """
    raw_sha256 = sha256_file(path)

    audio, sr = sf.read(str(path), dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)  # 스테레오면 모노로 다운믹스 (베이스라인은 mono라 실질 no-op)

    audio = audio - np.mean(audio)  # DC 오프셋 제거

    duration_sec = len(audio) / sr

    if sr != ASR_SR:
        waveform = torch.from_numpy(audio).unsqueeze(0)
        resampled = torchaudio.functional.resample(waveform, sr, ASR_SR)
        asr_16k = resampled.squeeze(0).numpy().astype(np.float32)
    else:
        asr_16k = audio.astype(np.float32)

    return CleanedAudio(
        native=audio.astype(np.float32),
        native_sr=sr,
        asr_16k=asr_16k,
        raw_sha256=raw_sha256,
        duration_sec=duration_sec,
    )

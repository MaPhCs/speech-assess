"""WhisperX 래퍼 — IR 생성기(§3 생성 순서: ASR+정렬 단계)가 쓰는 유일한 진입점.

모델 로드가 무거우므로(large-v3 + wav2vec2), 여러 파일을 처리할 때는 `WhisperXBackend`를
한 번만 만들어 재사용한다 (scripts/build_fixtures.py 참고).

CLAUDE.md §10 결정 로그(2026-09-05): 반드시 audio_io.load_and_clean()이 만든 DC-제거 16kHz
배열을 넘겨야 한다. whisperx.load_audio(path)로 원본 파일을 다시 읽지 않는다.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class AlignedWord:
    text: str
    t0: float | None
    t1: float | None
    conf: float | None


@dataclass
class AsrAlignResult:
    words: list[AlignedWord]
    language: str
    engine_name: str
    align_name: str


class WhisperXBackend:
    def __init__(
        self,
        model_size: str = "large-v3",
        device: str = "cuda",
        compute_type: str = "float16",
        language: str = "en",
    ) -> None:
        import whisperx

        self.language = language
        self.device = device
        self.engine_name = f"whisperx-{model_size}"

        self._model = whisperx.load_model(
            model_size,
            device,
            compute_type=compute_type,
            language=language,
            vad_method="silero",  # pyannote는 HF 게이트 토큰 필요 (CLAUDE.md §10, M0에서 확정)
        )
        self._align_model, self._align_meta = whisperx.load_align_model(
            language_code=language, device=device
        )
        self.align_name = f"wav2vec2-{language}"

    def transcribe_and_align(self, asr_16k: np.ndarray, batch_size: int = 16) -> AsrAlignResult:
        import whisperx

        result = self._model.transcribe(asr_16k, batch_size=batch_size, language=self.language)
        aligned = whisperx.align(
            result["segments"],
            self._align_model,
            self._align_meta,
            asr_16k,
            self.device,
            return_char_alignments=False,
        )

        words: list[AlignedWord] = []
        for seg in aligned["segments"]:
            for w in seg.get("words", []):
                words.append(
                    AlignedWord(
                        text=w["word"],
                        t0=w.get("start"),
                        t1=w.get("end"),
                        conf=w.get("score"),
                    )
                )

        return AsrAlignResult(
            words=words,
            language=result.get("language", self.language),
            engine_name=self.engine_name,
            align_name=self.align_name,
        )

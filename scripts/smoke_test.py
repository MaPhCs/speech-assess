#!/usr/bin/env python
"""
M0 smoke test (CLAUDE.md §7).

목표: 샘플 wav 하나로 다음 두 가지가 실제로 나오는지 확인한다.
  1. 단어 타임스탬프 (WhisperX: faster-whisper 전사 + wav2vec2 강제 정렬)
  2. F0 (Parselmouth/Praat)

이 스크립트는 M0 범위의 "도구 체인이 동작하는가" 확인용이다.
IR 생성 순서(§3)의 정식 구현(DC 오프셋 제거, frames npz 사이드카, units 어댑터 등)은
M1에서 한다 — 여기서는 하지 않는다.

사용:
    python scripts/smoke_test.py --audio /tmp/smoke.wav
"""
import argparse
import sys
import time

import numpy as np


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--audio", required=True, help="입력 wav 경로")
    p.add_argument("--model", default="large-v3", help="Whisper 모델 크기 (CLAUDE.md §6 기본: large-v3)")
    p.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    p.add_argument("--compute_type", default="float16")
    p.add_argument("--language", default="en")
    p.add_argument("--batch_size", type=int, default=16)
    return p.parse_args()


def run_asr_and_align(args):
    import whisperx

    t0 = time.time()
    print(f"[1/3] Whisper 모델 로드 중 ({args.model}, {args.device}, {args.compute_type})...")
    model = whisperx.load_model(
        args.model,
        args.device,
        compute_type=args.compute_type,
        language=args.language,
        vad_method="silero",  # pyannote VAD는 HF 게이트 토큰 필요 — silero는 불필요
    )

    print(f"[2/3] 전사 중: {args.audio}")
    audio = whisperx.load_audio(args.audio)
    result = model.transcribe(audio, batch_size=args.batch_size, language=args.language)
    print(f"      감지된 세그먼트 수: {len(result['segments'])}")

    print("[3/3] wav2vec2 강제 정렬 중...")
    align_model, align_meta = whisperx.load_align_model(
        language_code=result["language"], device=args.device
    )
    aligned = whisperx.align(
        result["segments"], align_model, align_meta, audio, args.device,
        return_char_alignments=False,
    )
    print(f"      ASR+정렬 총 소요시간: {time.time() - t0:.1f}s")
    return aligned


def run_f0(args):
    import parselmouth

    snd = parselmouth.Sound(args.audio)
    pitch = snd.to_pitch()
    f0_values = pitch.selected_array["frequency"]  # 0.0 = unvoiced
    voiced = f0_values[f0_values > 0]
    return {
        "n_frames": len(f0_values),
        "n_voiced": len(voiced),
        "voiced_ratio": len(voiced) / len(f0_values) if len(f0_values) else 0.0,
        "f0_mean_hz": float(np.mean(voiced)) if len(voiced) else None,
        "f0_median_hz": float(np.median(voiced)) if len(voiced) else None,
    }


def main():
    args = parse_args()

    print("=" * 60)
    print("ASR + 정렬 (WhisperX)")
    print("=" * 60)
    aligned = run_asr_and_align(args)

    words = [w for seg in aligned["segments"] for w in seg.get("words", [])]
    print(f"\n총 단어 수: {len(words)}")
    print("처음 10개 단어 타임스탬프:")
    for w in words[:10]:
        start = w.get("start")
        end = w.get("end")
        print(f"  {w['word']!r:15s} {start:.2f}s - {end:.2f}s" if start is not None
              else f"  {w['word']!r:15s} (타임스탬프 정렬 실패)")

    print("\n" + "=" * 60)
    print("F0 (Parselmouth)")
    print("=" * 60)
    f0 = run_f0(args)
    for k, v in f0.items():
        print(f"  {k}: {v}")

    if not words:
        print("\nFAIL: 단어 타임스탬프가 하나도 나오지 않음", file=sys.stderr)
        sys.exit(1)
    if f0["n_voiced"] == 0:
        print("\nFAIL: F0 유성 구간이 하나도 없음", file=sys.stderr)
        sys.exit(1)

    print("\nM0 smoke test: PASS")


if __name__ == "__main__":
    main()

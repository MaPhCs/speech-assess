"""IR 생성기 — §3/IR-spec §6 생성 순서를 그대로 구현한다:

    캡처 → ASR+정렬(WhisperX) → frames(Parselmouth)→npz → units 어댑터
    → pauses.loc → speaker_ref → sha256 → freeze

설계 메모 (M1, 2026-09-05):
  - `audio.path`/`audio.sha256`은 원본 녹음 파일이 아니라 **DC 오프셋 제거 후 저장한 안정 경로**를
    가리킨다. DC 오프셋은 캡처 체인의 결함이지 신호가 아니므로(session.md, CLAUDE.md §10),
    이후 모든 소비자가 참조할 "정본"은 정제된 파형이어야 R3(자기완결성)가 실제로 성립한다
    (원본을 가리키면 재현 시 또 DC를 제거해야 하는데 그 절차가 IR 안에 기록돼 있지 않다).
  - 캐시는 기본 off (IRCache(enabled=False)). 쉼 임계값·필러 사전 버전이 캐시 키에 없어서
    설정을 바꿔도 옛 결과가 나올 수 있음 (Fable 5.1 M1 리뷰 §2) — M6 배치 처리에서만 명시적으로 켠다.

M4(2026-09-08) 업데이트: units 어댑터를 M1의 잠정본(as_unit_en_v0_prelim, 쉼 경계만 사용)에서
실 구현(as_unit_en_v0, spaCy 의존구문분석)으로 교체. units_adapter 이름이 바뀌므로 캐시 키가
자동으로 달라져 기존 캐시와 섞이지 않는다. M1 fixture 3건도 이 커밋에서 재생성함.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import soundfile as sf

from src.adapters.units.as_unit_en_v0 import ADAPTER_NAME as UNITS_ADAPTER_NAME
from src.adapters.units.as_unit_en_v0 import assign_pause_loc, segment
from src.align.whisperx_align import WhisperXBackend
from src.ir import audio_quality
from src.ir.audio_io import load_and_clean
from src.ir.cache import IRCache, compute_cache_key
from src.ir.fillers import is_filler
from src.config import load_pipeline_config
from src.ir.frames import extract_and_save
from src.ir.schema import IR, AsrBlock, AudioBlock, Pause, PromptBlock, SpeakerRef, Token

IR_VERSION = "1.0"


@dataclass
class GeneratorPaths:
    audio_store: Path  # data/audio/ — DC 제거된 안정 사본
    frames_store: Path  # data/frames/ — npz 사이드카 (실 런타임 캐시; .gitignore의 data/에 포함)
    cache: Path  # data/ir/ 등 캐시 루트


def generate_ir(
    *,
    raw_audio_path: Path,
    response_id: str,
    prompt: PromptBlock,
    speaker_ref: SpeakerRef,
    backend: WhisperXBackend,
    filler_set: set[str],
    noise_floor_rms: float,
    paths: GeneratorPaths,
    pause_threshold_sec: float | None = None,
    lang: str = "en-US",
    use_cache: bool = False,
) -> IR:
    if pause_threshold_sec is None:
        # configs/pipeline.yaml이 지금까지 문서용으로만 있고 실제로 안 읽혀서 값이 하드코딩돼
        # 있던 걸 M3에서 바로잡음 (동일 값 0.25라 기존 fixture 재생성 불필요).
        pause_threshold_sec = load_pipeline_config()["pauses"]["boundary_threshold_sec"]
    cleaned = load_and_clean(raw_audio_path)

    # 안정 경로에 DC-제거 파형 저장 (원본 임시 경로가 사라져도 R3가 성립하도록 — Fable 5.1 §2-③)
    paths.audio_store.mkdir(parents=True, exist_ok=True)
    stable_audio_path = paths.audio_store / f"{response_id}.wav"
    if not stable_audio_path.exists():
        sf.write(str(stable_audio_path), cleaned.native, cleaned.native_sr, subtype="PCM_16")
    audio_sha256 = sha256_of(stable_audio_path)

    cache = IRCache(paths.cache, enabled=use_cache)
    cache_key = compute_cache_key(
        audio_sha256=audio_sha256,
        ir_version=IR_VERSION,
        asr_engine=backend.engine_name,
        align=backend.align_name,
        units_adapter=UNITS_ADAPTER_NAME,
    )
    hit = cache.get(cache_key)
    if hit is not None:
        return IR.model_validate_json(hit)  # 캐시 로드도 재검증 (손상 파일을 조용히 신뢰 안 함)

    # --- ASR + 정렬 ---
    asr_result = backend.transcribe_and_align(cleaned.asr_16k)

    tokens: list[Token] = []
    dropped = 0
    for i, w in enumerate(asr_result.words):
        if w.t0 is None or w.t1 is None:
            dropped += 1
            continue
        tokens.append(
            Token(
                i=i,
                text=w.text,
                t0=float(w.t0),
                t1=float(w.t1),
                conf=float(w.conf) if w.conf is not None else 0.0,
                is_filler=is_filler(w.text, filler_set),
            )
        )
    if dropped:
        print(f"[generate_ir:{response_id}] WARN: 정렬 실패로 {dropped}개 단어 드롭됨 (명시적 경고)")
    if not tokens:
        raise ValueError(f"{response_id}: 정렬된 단어가 하나도 없음 — IR 생성 불가 (조용한 0 금지)")

    mean_conf = sum(t.conf for t in tokens) / len(tokens)
    asr_block = AsrBlock(engine=backend.engine_name, align=backend.align_name, mean_conf=mean_conf)

    # --- pauses (loc은 units 이후 채움 — IR-spec §3) ---
    pauses: list[Pause] = []
    for a, b in zip(tokens, tokens[1:]):
        gap = b.t0 - a.t1
        if gap >= pause_threshold_sec:
            pauses.append(Pause(t0=a.t1, t1=b.t0, dur=gap, loc="unknown"))

    # --- frames (Parselmouth) → npz 사이드카 ---
    paths.frames_store.mkdir(parents=True, exist_ok=True)
    frames_path = paths.frames_store / f"{response_id}.npz"
    frames_result = extract_and_save(cleaned.native, cleaned.native_sr, frames_path)
    if frames_result.length_mismatch:
        print(f"[generate_ir:{response_id}] WARN: pitch/intensity 프레임 길이 불일치, min으로 truncate함")

    # --- units 어댑터 (M1 잠정본) ---
    units = segment(tokens, pauses)
    pauses = assign_pause_loc(pauses, units)

    # --- audio 품질 지표 ---
    snr_db, _activity, clipping_ratio = audio_quality.estimate(
        cleaned.native, cleaned.native_sr, noise_floor_rms
    )
    audio_block = AudioBlock(
        path=str(stable_audio_path),
        sha256=audio_sha256,
        duration_sec=cleaned.duration_sec,
        sr=cleaned.native_sr,
        snr_db=snr_db,
        clipping_ratio=clipping_ratio,
    )

    from src.ir.schema import FramesBlock, IRDraft

    draft = IRDraft()
    draft.ir_version = IR_VERSION
    draft.response_id = response_id
    draft.created_at = datetime.now(timezone.utc).astimezone().isoformat()
    draft.lang = lang
    draft.prompt = prompt
    draft.audio = audio_block
    draft.asr = asr_block
    draft.tokens = tokens
    draft.pauses = pauses
    draft.frames = FramesBlock(
        step=frames_result.step,
        store="sidecar",
        path=str(frames_result.path),
        sha256=frames_result.sha256,
        arrays=("f0_hz", "voiced", "intensity_db"),
    )
    draft.units_adapter = UNITS_ADAPTER_NAME
    draft.units = units
    draft.speaker_ref = speaker_ref

    ir = IR.freeze(draft)
    cache.put(cache_key, ir.model_dump_json())
    return ir


def sha256_of(path: Path) -> str:
    from src.ir.audio_io import sha256_file

    return sha256_file(path)


def write_fixture(ir: IR, out_json_path: Path) -> None:
    out_json_path.parent.mkdir(parents=True, exist_ok=True)
    out_json_path.write_text(json.dumps(json.loads(ir.model_dump_json()), ensure_ascii=False, indent=2))

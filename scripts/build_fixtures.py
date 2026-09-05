#!/usr/bin/env python
"""M1 fixture 3건 생성 (CLAUDE.md §7 M1 항목).

베이스라인 세션(data/baseline/baseline_2026-09-04/)의 실제 파일로 만든다 (HANDOFF.md 권장,
Fable 5.1 M1 리뷰가 실측 확인):
  - p_intro_01 (27.5s, 발화 26.4%) — 유효성 게이트 경계 + M0에서 확인된 ASR 환각 재현 케이스
  - p_narr_04  (67.5s, 발화 35.1%) — 가장 깨끗한 정상 경로 (단일 시제)
  - p_rp_09    (139s,  발화 25.3%) — 3시제 혼재 + 긴 발화 스트레스 케이스

출력:
  tests/fixtures/ir/<id>.json       — freeze된 IR (git 추적)
  tests/fixtures/sidecar/<id>.npz   — frames 사이드카 (git 추적; "frames/"라는 이름은
                                       .gitignore와 충돌하므로 쓰지 않음 — CLAUDE.md §10)

audio.path는 data/audio/<id>.wav(DC 제거본, gitignore 대상)를 가리킨다 — §5의 "오디오 없이
테스트" 취지대로, fixture 소비자(M2+ IR-only 추출기)는 이 파일이 없어도 동작해야 한다.
"""
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import yaml  # noqa: E402

from src.align.whisperx_align import WhisperXBackend  # noqa: E402
from src.ir import audio_quality  # noqa: E402
from src.ir.audio_io import load_and_clean  # noqa: E402
from src.ir.fillers import load_filler_set  # noqa: E402
from src.ir.generator import GeneratorPaths, generate_ir, write_fixture  # noqa: E402
from src.ir.schema import PromptBlock  # noqa: E402
from src.ir.speaker_profile import compute_self_session_speaker_ref  # noqa: E402

BASELINE_DIR = REPO_ROOT / "data" / "baseline" / "baseline_2026-09-04"
ALL_BASELINE_IDS = [
    "p_intro_01", "p_desc_02", "p_habit_03", "p_narr_04", "p_narr_05",
    "p_compare_06", "p_future_07", "p_rp_08", "p_rp_09", "p_opinion_10",
]
FIXTURE_IDS = ["p_intro_01", "p_narr_04", "p_rp_09"]


def load_prompts() -> dict[str, PromptBlock]:
    data = yaml.safe_load((REPO_ROOT / "configs" / "prompts" / "baseline_v0.yaml").read_text())
    out = {}
    for p in data["prompts"] if "prompts" in data else data:
        out[p["id"]] = PromptBlock(
            id=p["id"], text=p["text"], task_type=p["task_type"], target_level=p["target_level"]
        )
    return out


def main() -> None:
    prompts = load_prompts()
    filler_set = load_filler_set(REPO_ROOT / "configs" / "fillers.en.yaml")

    roomtone = load_and_clean(BASELINE_DIR / "roomtone.wav")
    noise_floor = audio_quality.noise_floor_rms(roomtone.native, roomtone.native_sr)
    print(f"noise_floor_rms = {noise_floor:.6f}")

    print("세션 전체(10개 파일)로 self_session speaker_ref 계산 중...")
    speaker_ref = compute_self_session_speaker_ref(
        [BASELINE_DIR / f"{pid}.wav" for pid in ALL_BASELINE_IDS]
    )
    print(f"speaker_ref = {speaker_ref}")

    print("WhisperX 모델 로드 중 (large-v3)...")
    backend = WhisperXBackend(model_size="large-v3", device="cuda", compute_type="float16")

    paths = GeneratorPaths(
        audio_store=REPO_ROOT / "data" / "audio",
        frames_store=REPO_ROOT / "tests" / "fixtures" / "sidecar",
        cache=REPO_ROOT / "data" / "ir_cache",
    )

    for pid in FIXTURE_IDS:
        print(f"\n=== {pid} ===")
        ir = generate_ir(
            raw_audio_path=BASELINE_DIR / f"{pid}.wav",
            response_id=pid,
            prompt=prompts[pid],
            speaker_ref=speaker_ref,
            backend=backend,
            filler_set=filler_set,
            noise_floor_rms=noise_floor,
            paths=paths,
            use_cache=False,
        )
        out_path = REPO_ROOT / "tests" / "fixtures" / "ir" / f"{pid}.json"
        write_fixture(ir, out_path)
        print(f"단어 {len(ir.tokens)}개, 유닛 {len(ir.units)}개, 쉼 {len(ir.pauses)}개 → {out_path}")

    print("\nfixture 3건 생성 완료.")


if __name__ == "__main__":
    main()

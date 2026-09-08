#!/usr/bin/env python
"""M5 CLI 연습 루프 — 녹음→채점→피드백 1사이클 (CLAUDE.md §7 M5/M8).

사용:
    python scripts/practice.py --audio my_response.wav --prompt_id p_narr_04

옵션:
    --prompt_set   configs/prompts/<이름>.yaml (기본 opic_ih_v0)
    --no_content   content(LLM judge) 차원 생략 — API 키 없이 fluency/discourse만 확인
    --roomtone     조용한 방 녹음(있으면 더 정확한 SNR). 없으면 응답 자체에서 근사.
    --html_report  이 경로에 사람이 보기 좋은 HTML 리포트도 저장 (M8, src/report/html_report.py)

보정(calibrator)은 `src/scoring/calibrate.py:load_calibrator()`가 고른다 —
configs/calibration/ridge_opic_ih_v1.json이 있으면 RidgeCalibrator, 없으면 Identity.
**주의(M8, 2026-09-08 확인)**: 지금 학습된 ridge는 S&I dev-P1 표본(마크 2.0~5.0)만 봤다 —
그보다 낮은 화자(예: 우리 IL 수준 baseline)는 학습 집단에 아예 없던 하위 모집단이라
회귀선을 외삽하는 셈이다. normalize()가 원점수를 [0,1]로 클램프해버려서 이건
RidgeCalibrator의 범위 경고(stderr)로는 안 잡힌다(직접 확인함) — 경고가 없어도
IL 수준 화자의 종합 점수 절대값은 곧이곧대로 믿지 말 것 (src/scoring/calibrate.py의
RidgeCalibrator docstring 참고).

speaker_ref는 이 응답 하나만으로 self_session을 계산한다(§10 콜드스타트 규칙의 단순화 —
세션 전체를 모아 계산하는 완전한 버전과 data/profiles/ 영속 저장은 M5 범위 밖으로 미룸,
실제로 여러 응답을 모아 쓰는 시점(M7+ 운율 정규화)에 다시 볼 것).
"""
import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

import yaml  # noqa: E402

from src.align.whisperx_align import WhisperXBackend  # noqa: E402
from src.ir import audio_quality  # noqa: E402
from src.ir.audio_io import load_and_clean  # noqa: E402
from src.ir.fillers import load_filler_set  # noqa: E402
from src.ir.generator import GeneratorPaths, generate_ir  # noqa: E402
from src.ir.schema import PromptBlock  # noqa: E402
from src.ir.speaker_profile import compute_self_session_speaker_ref  # noqa: E402
from src.llm.factory import load_llm_backend  # noqa: E402
from src.report.html_report import write_html_report  # noqa: E402
from src.scoring.calibrate import load_calibrator  # noqa: E402
from src.scoring.pipeline import score_response  # noqa: E402


def load_prompt(prompt_set: str, prompt_id: str) -> PromptBlock:
    path = REPO_ROOT / "configs" / "prompts" / f"{prompt_set}.yaml"
    data = yaml.safe_load(path.read_text())
    for p in data["prompts"]:
        if p["id"] == prompt_id:
            return PromptBlock(
                id=p["id"], text=p["text"], task_type=p["task_type"], target_level=p["target_level"]
            )
    raise SystemExit(f"prompt_id {prompt_id!r}를 {path}에서 못 찾음")


def print_report(report: dict) -> None:
    print("\n" + "=" * 60)
    print(f"응답: {report['response_id']}  게이트: {report['gate']}")
    if report["gate_reasons"]:
        for r in report["gate_reasons"]:
            print(f"  - {r}")
    print("=" * 60)

    if report["gate"] == "FAIL":
        print("점수 없음 (유효성 게이트 FAIL) — 위 이유를 확인하세요.")
        return

    print("\n[원시 지표]")
    for k, v in sorted(report["raw_features"].items()):
        print(f"  {k:32s} {v:.3f}")

    print(f"\n[차원 점수] (0~1, 보정={report['provenance']['calibrator']})")
    for dim_id, score in report["dims_calibrated"].items():
        print(f"  {dim_id:20s} {score:.3f}")
    if report["missing_dims"]:
        print(f"  (생략됨: {', '.join(report['missing_dims'])})")

    print(f"\n종합: {report['overall']:.3f}")
    print(f"보정: {report['provenance']['calibrator']}"
          f" | judge_backend: {report['provenance']['judge_backend']}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--audio", required=True, type=Path)
    ap.add_argument("--prompt_id", required=True)
    ap.add_argument("--prompt_set", default="opic_ih_v0")
    ap.add_argument("--roomtone", type=Path, default=None)
    ap.add_argument("--no_content", action="store_true")
    ap.add_argument("--html_report", type=Path, default=None)
    args = ap.parse_args()

    prompt = load_prompt(args.prompt_set, args.prompt_id)
    filler_set = load_filler_set(REPO_ROOT / "configs" / "fillers.en.yaml")

    if args.roomtone:
        rt = load_and_clean(args.roomtone)
        noise_floor = audio_quality.noise_floor_rms(rt.native, rt.native_sr)
    else:
        cleaned = load_and_clean(args.audio)
        noise_floor = audio_quality.estimate_noise_floor_from_response(cleaned.native, cleaned.native_sr)
        print("(roomtone 없음 — 응답 자체에서 노이즈 플로어 근사, 정확도 낮을 수 있음)")

    print("세션 speaker_ref 계산 중 (이 응답 1건 기준, self_session 단순화)...")
    speaker_ref = compute_self_session_speaker_ref([args.audio])

    print("WhisperX 모델 로드 중 (large-v3)...")
    backend_asr = WhisperXBackend(model_size="large-v3", device="cuda", compute_type="float16")

    paths = GeneratorPaths(
        audio_store=REPO_ROOT / "data" / "audio",
        frames_store=REPO_ROOT / "data" / "frames",
        cache=REPO_ROOT / "data" / "ir_cache",
    )
    ir = generate_ir(
        raw_audio_path=args.audio,
        response_id=f"practice_{args.audio.stem}",
        prompt=prompt,
        speaker_ref=speaker_ref,
        backend=backend_asr,
        filler_set=filler_set,
        noise_floor_rms=noise_floor,
        paths=paths,
    )

    llm_backend = None
    if not args.no_content:
        try:
            llm_backend = load_llm_backend()
        except RuntimeError as e:
            print(f"(content judge 생략 — LLM 백엔드 준비 실패: {e})")

    report = score_response(ir, llm_backend=llm_backend, calibrator=load_calibrator())
    print_report(report)

    if args.html_report:
        write_html_report(report, args.html_report)
        print(f"\nHTML 리포트 저장됨: {args.html_report}")


if __name__ == "__main__":
    main()

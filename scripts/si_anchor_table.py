#!/usr/bin/env python
"""M6: S&I SLA 마크 분포로 opic_ih_v1 루브릭의 lo/hi를 추정 (CLAUDE.md §4.4).

방법: 제출자를 마크 기준 정렬 후 하위/상위 구간(기본 1/3씩)의 평균 지표값을 lo/hi로 삼는다.
N이 작으면(기본 30명) 잡음이 크므로, 이 스크립트는 **바로 rubric yaml을 덮어쓰지 않는다** —
결과와 상관계수를 보여주고, 실제로 반영할지는 사람이 판단한다.

SLA 마크는 제출자(submission) 단위 — 한 제출자가 여러 파일(part 내 여러 문항)을 갖고
있어서, 제출자별로 파일들의 지표를 평균 낸 뒤 그 제출자의 마크와 짝짓는다.

사용:
    python scripts/si_anchor_table.py --part P1 --n_submissions 30 --seed 42
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from src.align.whisperx_align import WhisperXBackend  # noqa: E402
from src.corpus.sandi import REF_DIR, parse_flist, parse_marks, submission_id_from_file_id  # noqa: E402
from src.extractors.discourse import DiscourseExtractor  # noqa: E402
from src.extractors.fluency import FluencyTemporalExtractor  # noqa: E402
from src.ir import audio_quality  # noqa: E402
from src.ir.audio_io import load_and_clean  # noqa: E402
from src.ir.fillers import load_filler_set  # noqa: E402
from src.ir.generator import GeneratorPaths, generate_ir  # noqa: E402
from src.ir.schema import PromptBlock  # noqa: E402
from src.ir.speaker_profile import compute_self_session_speaker_ref  # noqa: E402

FEATURES = [
    "discourse.clauses_per_unit",
    "discourse.tense_coverage",
    "fluency.mlr_sec",
    "fluency.filler_per_min",
]

PLACEHOLDER_PROMPT = PromptBlock(
    id="sandi_ingest", text="", task_type="sandi_ingest", target_level="unknown"
)


def stratified_submission_sample(marks: dict[str, float], files_by_sub: dict[str, list],
                                  n: int, seed: int) -> list[str]:
    subs = sorted((s for s in marks if s in files_by_sub), key=lambda s: marks[s])
    if n >= len(subs):
        return subs
    # 마크 오름차순 정렬 후 균등 간격 인덱스로 뽑아 점수대 전체를 대표하게 함(계통 표집)
    step = len(subs) / n
    return [subs[int(i * step)] for i in range(n)]


def process_submission(sub_id: str, files: list[Path], backend, filler_set, paths) -> dict[str, float] | None:
    feature_lists: dict[str, list[float]] = {f: [] for f in FEATURES}
    for audio_path in files:
        try:
            cleaned = load_and_clean(audio_path)
            noise_floor = audio_quality.estimate_noise_floor_from_response(cleaned.native, cleaned.native_sr)
            speaker_ref = compute_self_session_speaker_ref([audio_path])
            ir = generate_ir(
                raw_audio_path=audio_path,
                response_id=f"sandi_{audio_path.stem}",
                prompt=PLACEHOLDER_PROMPT,
                speaker_ref=speaker_ref,
                backend=backend,
                filler_set=filler_set,
                noise_floor_rms=noise_floor,
                paths=paths,
            )
            feats = {}
            feats.update(FluencyTemporalExtractor().extract(ir))
            feats.update(DiscourseExtractor().extract(ir))
            for f in FEATURES:
                feature_lists[f].append(feats[f])
        except Exception as e:  # noqa: BLE001
            print(f"    ({audio_path.name} 실패: {e})")

    if not feature_lists[FEATURES[0]]:
        return None
    return {f: statistics.mean(v) for f, v in feature_lists.items() if v}


def pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    if n < 2:
        return float("nan")
    mx, my = statistics.mean(xs), statistics.mean(ys)
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    sx = (sum((x - mx) ** 2 for x in xs)) ** 0.5
    sy = (sum((y - my) ** 2 for y in ys)) ** 0.5
    return cov / (sx * sy) if sx and sy else float("nan")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="P1")
    ap.add_argument("--n_submissions", type=int, default=30)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--save_cache", type=Path, default=None,
                     help="제출자별 평균 지표+마크를 여기에 저장 (M8 ridge 학습 등 재사용용)")
    args = ap.parse_args()

    marks = parse_marks(REF_DIR / "sla-marks" / f"dev-sla-{args.part}.tsv")
    flist = parse_flist(REF_DIR / "flists.flac" / f"dev-sla-{args.part}.tsv")

    files_by_sub: dict[str, list[Path]] = {}
    for fid, path in flist.items():
        if path.exists():
            files_by_sub.setdefault(submission_id_from_file_id(fid), []).append(path)

    sample_subs = stratified_submission_sample(marks, files_by_sub, args.n_submissions, args.seed)
    print(f"제출자 {len(marks)}명 중 {len(sample_subs)}명 계통표집 (점수 오름차순 균등 간격)")
    print(f"마크 범위: {min(marks[s] for s in sample_subs)} ~ {max(marks[s] for s in sample_subs)}")

    filler_set = load_filler_set(REPO_ROOT / "configs" / "fillers.en.yaml")
    print("WhisperX 모델 로드 중 (large-v3)...")
    backend = WhisperXBackend(model_size="large-v3", device="cuda", compute_type="float16")
    paths = GeneratorPaths(
        audio_store=REPO_ROOT / "data" / "audio",
        frames_store=REPO_ROOT / "data" / "frames",
        cache=REPO_ROOT / "data" / "ir_cache",
    )

    rows: list[tuple[str, float, dict[str, float]]] = []
    for i, sub_id in enumerate(sample_subs):
        print(f"[{i+1}/{len(sample_subs)}] {sub_id} (mark={marks[sub_id]}, "
              f"{len(files_by_sub[sub_id])}개 파일)")
        feats = process_submission(sub_id, files_by_sub[sub_id], backend, filler_set, paths)
        if feats:
            rows.append((sub_id, marks[sub_id], feats))
        else:
            print(f"    전부 실패 — 건너뜀")

    print(f"\n성공: {len(rows)}/{len(sample_subs)}명")
    rows.sort(key=lambda r: r[1])  # 마크 오름차순

    print("\n제출자    마크  " + "  ".join(f"{f:24s}" for f in FEATURES))
    for sub_id, mark, feats in rows:
        print(f"{sub_id:12s} {mark:4.1f}  " + "  ".join(f"{feats[f]:24.3f}" for f in FEATURES))

    print("\n[상관계수 (Pearson r vs mark)]")
    for f in FEATURES:
        xs = [feats[f] for _, _, feats in rows]
        ys = [mark for _, mark, _ in rows]
        print(f"  {f:28s} r={pearson(xs, ys):+.3f}")

    if args.save_cache:
        cache_data = [{"submission_id": sid, "mark": mark, "features": feats} for sid, mark, feats in rows]
        args.save_cache.write_text(json.dumps(cache_data, indent=2))
        print(f"\n캐시 저장됨: {args.save_cache} ({len(cache_data)}명, 재실행 없이 재사용 가능)")

    third = max(1, len(rows) // 3)
    low_group = rows[:third]
    high_group = rows[-third:]
    print(f"\n[제안 lo/hi] (하위 {len(low_group)}명 평균 vs 상위 {len(high_group)}명 평균, "
          f"참고용 — rubric yaml은 자동 갱신 안 함)")
    for f in FEATURES:
        lo = statistics.mean(feats[f] for _, _, feats in low_group)
        hi = statistics.mean(feats[f] for _, _, feats in high_group)
        print(f"  {f:28s} lo={lo:.3f}  hi={hi:.3f}")


if __name__ == "__main__":
    main()

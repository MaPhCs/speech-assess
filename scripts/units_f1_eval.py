#!/usr/bin/env python
"""M6: as_unit_en_v0 경계 vs S&I 수동 전사(dev-asr.stm) 경계 F1 검증 (CLAUDE.md §4.2).

F1 < 0.7이면 임계값(STRONG_PAUSE_SEC/WEAK_PAUSE_SEC) 그리드 탐색을 자동으로 돈다 —
그리드 탐색은 ASR을 다시 안 돌리고 캐시된 (tokens, pauses)로 segment()만 재호출해서 빠르다.

사용:
    python scripts/units_f1_eval.py --n 200 --seed 42 --tolerance 0.3
"""
import argparse
import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from src.adapters.units import as_unit_en_v0  # noqa: E402
from src.align.whisperx_align import WhisperXBackend  # noqa: E402
from src.corpus.sandi import REF_DIR, parse_flist, parse_stm, submission_id_from_file_id  # noqa: E402
from src.ir import audio_quality  # noqa: E402
from src.ir.audio_io import load_and_clean  # noqa: E402
from src.ir.fillers import is_filler, load_filler_set  # noqa: E402
from src.ir.schema import Token  # noqa: E402
from src.ir.speaker_profile import compute_self_session_speaker_ref  # noqa: E402

TOLERANCE_DEFAULT = 0.3


@dataclass
class CachedFile:
    file_id: str
    tokens: tuple[Token, ...]
    pauses: tuple
    ref_boundaries: list[float]


def stm_boundaries(segments) -> list[float]:
    segs = sorted(segments, key=lambda s: s.t0)
    return [s.t1 for s in segs[:-1]]  # 마지막 세그먼트 끝은 "경계"가 아니라 응답 끝


def build_tokens_and_pauses(audio_path: Path, backend: WhisperXBackend, filler_set: set[str],
                             pause_threshold_sec: float):
    cleaned = load_and_clean(audio_path)
    asr_result = backend.transcribe_and_align(cleaned.asr_16k)

    tokens = []
    for i, w in enumerate(asr_result.words):
        if w.t0 is None or w.t1 is None:
            continue
        tokens.append(Token(i=i, text=w.text, t0=float(w.t0), t1=float(w.t1),
                             conf=float(w.conf or 0.0), is_filler=is_filler(w.text, filler_set)))
    tokens = tuple(tokens)

    pauses = []
    from src.ir.schema import Pause
    for a, b in zip(tokens, tokens[1:]):
        gap = b.t0 - a.t1
        if gap >= pause_threshold_sec:
            pauses.append(Pause(t0=a.t1, t1=b.t0, dur=gap, loc="unknown"))
    return tokens, tuple(pauses)


def match_boundaries(ref: list[float], pred: list[float], tolerance: float) -> tuple[int, int, int]:
    """탐욕적 최근접 매칭. 반환: (tp, n_pred, n_ref)."""
    used_ref = [False] * len(ref)
    tp = 0
    for p in pred:
        best_idx, best_dist = None, tolerance + 1e-9
        for i, r in enumerate(ref):
            if used_ref[i]:
                continue
            d = abs(p - r)
            if d <= tolerance and d < best_dist:
                best_idx, best_dist = i, d
        if best_idx is not None:
            used_ref[best_idx] = True
            tp += 1
    return tp, len(pred), len(ref)


def f1_for_threshold(cached: list[CachedFile], strong: float, weak: float, tolerance: float,
                      coord_conj: set[str] | None = None):
    as_unit_en_v0.STRONG_PAUSE_SEC = strong
    as_unit_en_v0.WEAK_PAUSE_SEC = weak
    if coord_conj is not None:
        as_unit_en_v0.COORD_CONJ = coord_conj
    tp_sum = pred_sum = ref_sum = 0
    for c in cached:
        units = as_unit_en_v0.segment(c.tokens, c.pauses)
        pred_boundaries = [u.t1 for u in units[:-1]] if len(units) > 1 else []
        tp, n_pred, n_ref = match_boundaries(c.ref_boundaries, pred_boundaries, tolerance)
        tp_sum += tp
        pred_sum += n_pred
        ref_sum += n_ref
    precision = tp_sum / pred_sum if pred_sum else 0.0
    recall = tp_sum / ref_sum if ref_sum else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return precision, recall, f1


def save_cache(cached: list[CachedFile], path: Path) -> None:
    data = [
        {
            "file_id": c.file_id,
            "tokens": [t.model_dump() for t in c.tokens],
            "pauses": [p.model_dump() for p in c.pauses],
            "ref_boundaries": c.ref_boundaries,
        }
        for c in cached
    ]
    path.write_text(json.dumps(data))


def load_cache(path: Path) -> list[CachedFile]:
    from src.ir.schema import Pause

    data = json.loads(path.read_text())
    out = []
    for d in data:
        tokens = tuple(Token(**t) for t in d["tokens"])
        pauses = tuple(Pause(**p) for p in d["pauses"])
        out.append(CachedFile(d["file_id"], tokens, pauses, d["ref_boundaries"]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--tolerance", type=float, default=TOLERANCE_DEFAULT)
    ap.add_argument("--cache_file", type=Path, default=None,
                     help="있으면 ASR 재실행 없이 여기서 tokens/pauses를 불러온다")
    ap.add_argument("--save_cache", type=Path, default=None,
                     help="이번에 계산한 tokens/pauses를 여기에 저장(다음번 재실험용)")
    args = ap.parse_args()

    if args.cache_file and args.cache_file.exists():
        print(f"캐시 로드: {args.cache_file}")
        cached = load_cache(args.cache_file)
        print(f"{len(cached)}개 파일 로드됨 (ASR 재실행 없음)")
    else:
        flist = parse_flist(REF_DIR / "flists.flac" / "dev-asr.tsv")
        stm = parse_stm(REF_DIR / "stms" / "dev-asr.stm")

        candidates = [fid for fid in flist if fid in stm and flist[fid].exists()]
        random.Random(args.seed).shuffle(candidates)
        sample = candidates[: args.n]
        print(f"후보 {len(candidates)}개 중 {len(sample)}개 샘플 (seed={args.seed})")

        filler_set = load_filler_set(REPO_ROOT / "configs" / "fillers.en.yaml")
        pause_threshold = 0.25  # 원본 쉼 목록 임계값. STRONG/WEAK는 segment() 호출 시점 값을 씀

        print("WhisperX 모델 로드 중 (large-v3)...")
        backend = WhisperXBackend(model_size="large-v3", device="cuda", compute_type="float16")

        cached = []
        n_failed = 0
        for i, fid in enumerate(sample):
            try:
                tokens, pauses = build_tokens_and_pauses(flist[fid], backend, filler_set, pause_threshold)
                if not tokens:
                    n_failed += 1
                    continue
                cached.append(CachedFile(fid, tokens, pauses, stm_boundaries(stm[fid])))
            except Exception as e:  # noqa: BLE001 — 코퍼스 대량 처리라 개별 파일 실패는 건너뛰고 계속
                n_failed += 1
                print(f"  [{i}] {fid}: 실패 — {e}")
            if (i + 1) % 20 == 0:
                print(f"  {i+1}/{len(sample)} 처리됨 (실패 {n_failed})")

        print(f"\n처리 완료: 성공 {len(cached)}, 실패 {n_failed}")

        if args.save_cache:
            save_cache(cached, args.save_cache)
            print(f"캐시 저장됨: {args.save_cache} (다음부터 --cache_file로 재사용 가능)")

    p, r, f1 = f1_for_threshold(cached, as_unit_en_v0.STRONG_PAUSE_SEC, as_unit_en_v0.WEAK_PAUSE_SEC,
                                 args.tolerance)
    print(f"\n기본 임계값(strong={as_unit_en_v0.STRONG_PAUSE_SEC}, weak={as_unit_en_v0.WEAK_PAUSE_SEC}): "
          f"P={p:.3f} R={r:.3f} F1={f1:.3f}")

    ORIG_COORD_CONJ = set(as_unit_en_v0.COORD_CONJ)
    EXPANDED_COORD_CONJ = ORIG_COORD_CONJ | {
        "however", "therefore", "meanwhile", "though", "although", "anyway",
        "also", "besides", "furthermore", "moreover", "otherwise", "well",
    }

    if f1 < 0.7:
        print("\nF1 < 0.7 — §4.2 규칙대로 임계값 그리드 탐색 (ASR 재실행 없이 캐시된 토큰/쉼 재사용)")
        best = (f1, as_unit_en_v0.STRONG_PAUSE_SEC, as_unit_en_v0.WEAK_PAUSE_SEC, p, r, "orig")
        for conj_name, conj_set in [("orig", ORIG_COORD_CONJ), ("expanded", EXPANDED_COORD_CONJ)]:
            for strong in (0.3, 0.4, 0.5, 0.6, 0.7):
                for weak in (0.15, 0.2, 0.25, 0.3):
                    if weak >= strong:
                        continue
                    p2, r2, f12 = f1_for_threshold(cached, strong, weak, args.tolerance, conj_set)
                    print(f"  conj={conj_name:9s} strong={strong} weak={weak}: "
                          f"P={p2:.3f} R={r2:.3f} F1={f12:.3f}")
                    if f12 > best[0]:
                        best = (f12, strong, weak, p2, r2, conj_name)
        print(f"\n최고: F1={best[0]:.3f} (strong={best[1]}, weak={best[2]}, conj={best[5]}, "
              f"P={best[3]:.3f}, R={best[4]:.3f})")
    else:
        print("F1 >= 0.7 — 그리드 탐색 불필요 (§4.2)")


if __name__ == "__main__":
    main()

#!/usr/bin/env python
"""M6: 단어 인덱스 기반 units F1 재측정 — 시간 오차를 완전히 배제한다.

배경 (2026-09-08): 시간 기반 F1(units_f1_eval.py, STM 타임스탬프 vs 우리 유닛 t1)은
tolerance를 아무리 조정해도 F1~0.10 근처에서 안 움직였다. 진단 결과 시간 오차 자체는
크지 않았고(중앙값 0.48s), 진짜 원인은 분절 단위 개수 차이(파일당 우리 7.06개 vs
참조 2.87개)였다. `annotations/dev-trans-ref.json`은 타임스탬프 대신 단어열에 직접
"speech-unit-statement" 태그를 박아둬서 시간 정렬 문제를 원천적으로 피할 수 있다 —
이 스크립트는 그 방식으로 다시 잰다.

캐시 재사용: units_f1_eval.py가 만든 --save_cache JSON(tokens/pauses, ASR 결과)을
그대로 쓴다 — ASR을 다시 안 돌려서 즉시 실행된다.

사용:
    python scripts/units_f1_wordindex.py --cache_file /tmp/units_f1_cache.json
"""
import argparse
import difflib
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from src.adapters.units import as_unit_en_v0  # noqa: E402
from src.corpus.sandi import REF_DIR  # noqa: E402
from src.ir.schema import Pause, Token  # noqa: E402

WORD_RE = re.compile(r"[a-z']+")


def clean_word(text: str) -> str:
    m = WORD_RE.findall(text.lower())
    return "".join(m)  # 구두점 제거, 소문자 통일


def load_trans_ref(path: Path) -> dict[str, tuple[list[str], set[int]]]:
    """file_id -> (단어열, "이 단어 다음이 경계"인 단어 인덱스 집합)."""
    data = json.loads(path.read_text())
    out = {}
    for entry in data["files"]:
        words: list[str] = []
        boundaries: set[int] = set()
        for item in entry["Transcript"]:
            if "word" in item:
                words.append(clean_word(item["word"]))
            elif item.get("tag") == "speech-unit-statement" and words:
                boundaries.add(len(words) - 1)  # 방금 추가한 단어 다음이 경계
        out[entry["File-id"]] = (words, boundaries)
    return out


def load_cache(path: Path):
    data = json.loads(path.read_text())
    out = []
    for d in data:
        tokens = tuple(Token(**t) for t in d["tokens"])
        pauses = tuple(Pause(**p) for p in d["pauses"])
        out.append((d["file_id"], tokens, pauses))
    return out


def align_boundaries(our_words: list[str], our_boundary_idxs: set[int],
                      ref_words: list[str], ref_boundary_idxs: set[int],
                      word_tol: int = 1) -> tuple[int, int, int]:
    """difflib로 정렬해 매칭 구간 내 인덱스만 비교. 반환: (tp, n_pred, n_ref)."""
    sm = difflib.SequenceMatcher(a=our_words, b=ref_words, autojunk=False)
    our_to_ref: dict[int, int] = {}
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            our_to_ref[blk.a + k] = blk.b + k

    mapped_pred = {our_to_ref[i] for i in our_boundary_idxs if i in our_to_ref}

    used_ref = set()
    tp = 0
    for p in mapped_pred:
        best = None
        for r in ref_boundary_idxs:
            if r in used_ref:
                continue
            if abs(p - r) <= word_tol and (best is None or abs(p - r) < abs(p - best)):
                best = r
        if best is not None:
            used_ref.add(best)
            tp += 1
    return tp, len(mapped_pred), len(ref_boundary_idxs)


def f1_for_config(cached, trans_ref, strong: float, weak: float, coord_conj: set[str] | None,
                   allow_isolated: bool = True):
    as_unit_en_v0.STRONG_PAUSE_SEC = strong
    as_unit_en_v0.WEAK_PAUSE_SEC = weak
    as_unit_en_v0.ALLOW_ISOLATED_FRAGMENTS = allow_isolated
    if coord_conj is not None:
        as_unit_en_v0.COORD_CONJ = coord_conj

    tp_sum = pred_sum = ref_sum = 0
    n_matched_files = 0
    for file_id, tokens, pauses in cached:
        if file_id not in trans_ref:
            continue
        ref_words, ref_boundaries = trans_ref[file_id]
        if not ref_words:
            continue
        n_matched_files += 1

        units = as_unit_en_v0.segment(tokens, pauses)
        our_words = [clean_word(t.text) for t in tokens]
        our_boundary_idxs = {u.token_range[1] - 1 for u in units[:-1]} if len(units) > 1 else set()

        tp, n_pred, n_ref = align_boundaries(our_words, our_boundary_idxs, ref_words, ref_boundaries)
        tp_sum += tp
        pred_sum += n_pred
        ref_sum += n_ref

    precision = tp_sum / pred_sum if pred_sum else 0.0
    recall = tp_sum / ref_sum if ref_sum else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return precision, recall, f1, n_matched_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache_file", type=Path, required=True)
    args = ap.parse_args()

    cached = load_cache(args.cache_file)
    trans_ref = load_trans_ref(REF_DIR / "annotations" / "dev-trans-ref.json")
    print(f"캐시 {len(cached)}개 파일, trans-ref {len(trans_ref)}개 파일")

    ORIG_CONJ = set(as_unit_en_v0.COORD_CONJ)
    EXPANDED_CONJ = ORIG_CONJ | {
        "however", "therefore", "meanwhile", "though", "although", "anyway",
        "also", "besides", "furthermore", "moreover", "otherwise", "well",
    }

    p, r, f1, n = f1_for_config(cached, trans_ref, as_unit_en_v0.STRONG_PAUSE_SEC,
                                 as_unit_en_v0.WEAK_PAUSE_SEC, None)
    print(f"\n기본 임계값(strong=0.5, weak=0.25), 매칭된 파일 {n}개: P={p:.3f} R={r:.3f} F1={f1:.3f}")

    print("\n[그리드 탐색 — 단어 인덱스 기준, ASR 재실행 없음, 고립조각 규칙 on/off 포함]")
    best = (f1, 0.5, 0.25, "orig", True, p, r)
    for allow_isolated in (True, False):
        for conj_name, conj_set in [("orig", ORIG_CONJ), ("expanded", EXPANDED_CONJ)]:
            for strong in (0.3, 0.4, 0.5, 0.6, 0.7, 1.0, 1.5):
                for weak in (0.15, 0.2, 0.25, 0.3, 0.5):
                    if weak >= strong:
                        continue
                    p2, r2, f12, _ = f1_for_config(cached, trans_ref, strong, weak, conj_set, allow_isolated)
                    print(f"  isolated={allow_isolated!s:5s} conj={conj_name:9s} strong={strong:.1f} "
                          f"weak={weak:.2f}: P={p2:.3f} R={r2:.3f} F1={f12:.3f}")
                    if f12 > best[0]:
                        best = (f12, strong, weak, conj_name, allow_isolated, p2, r2)

    print(f"\n최고: F1={best[0]:.3f} (strong={best[1]}, weak={best[2]}, conj={best[3]}, "
          f"isolated={best[4]}, P={best[5]:.3f}, R={best[6]:.3f})")


if __name__ == "__main__":
    main()

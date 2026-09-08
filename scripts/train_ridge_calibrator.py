#!/usr/bin/env python
"""M8: RidgeCalibrator 계수 학습. scripts/si_anchor_table.py --save_cache로 만든
제출자별 (features, mark) 데이터로 차원별 1차원 ridge 회귀를 학습한다.

계수는 configs/calibration/ridge_opic_ih_v1.json에 저장 — 코드가 아니라 데이터라
git에 커밋되고, RidgeCalibrator는 이 파일만 읽지 sklearn을 런타임에 필요로 하지 않는다.

사용:
    python scripts/train_ridge_calibrator.py --cache_file /tmp/anchor_cache.json
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from sklearn.linear_model import Ridge  # noqa: E402

from src.scoring.pipeline import _dimension_score, load_rubric  # noqa: E402

MARK_MAX = 6.0  # sla-marks README: 0-6점 척도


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
    ap.add_argument("--cache_file", type=Path, required=True)
    ap.add_argument("--out", type=Path,
                     default=REPO_ROOT / "configs" / "calibration" / "ridge_opic_ih_v1.json")
    ap.add_argument("--alpha", type=float, default=1.0, help="ridge 정규화 강도")
    ap.add_argument("--dataset_name", default="si2025-dev-P1")
    args = ap.parse_args()

    rows = json.loads(args.cache_file.read_text())
    rubric = load_rubric()
    feature_dims = [d for d in rubric["dimensions"] if "features" in d]  # judge형(content) 제외

    marks_norm = [r["mark"] / MARK_MAX for r in rows]

    dim_coeffs = {}
    calibrated_by_dim = {}
    for dim_cfg in feature_dims:
        dim_id = dim_cfg["id"]
        raw_scores = [_dimension_score(dim_cfg, r["features"]) for r in rows]

        model = Ridge(alpha=args.alpha)
        X = [[x] for x in raw_scores]
        model.fit(X, marks_norm)
        slope, intercept = float(model.coef_[0]), float(model.intercept_)

        calibrated = [max(0.0, min(1.0, slope * x + intercept)) for x in raw_scores]
        # 주의: 선형 사상은 Pearson r을 바꾸지 못한다(클램핑으로 값이 잘리지 않는 한
        # r_before==r_after가 정상 — "보정으로 상관이 좋아짐"이 아니라 "원점수의
        # 척도/편향을 마크 스케일에 맞춤"이 이 단계의 실제 목적이다. 상관 자체를
        # 올리려면 M6처럼 더 나은 feature/lo-hi가 필요하지 calibrator 몫이 아니다).
        r = pearson(raw_scores, marks_norm)

        dim_coeffs[dim_id] = {
            "slope": slope,
            "intercept": intercept,
            "raw_range": [min(raw_scores), max(raw_scores)],  # 외삽 경고용(RidgeCalibrator.apply)
        }
        calibrated_by_dim[dim_id] = calibrated
        print(f"{dim_id:16s} slope={slope:+.3f} intercept={intercept:+.3f}  r={r:+.3f}")

    total_weight = sum(d["weight"] for d in feature_dims)
    overall = [
        sum(calibrated_by_dim[d["id"]][i] * d["weight"] for d in feature_dims) / total_weight
        for i in range(len(rows))
    ]
    r_overall = pearson(overall, marks_norm)
    print(f"\n종합(가중평균, content 제외) r={r_overall:+.3f}, n={len(rows)}")

    provenance = f"ridge@{args.dataset_name},n={len(rows)},r={r_overall:.2f}"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"provenance": provenance, "dimensions": dim_coeffs}, indent=2))
    print(f"\n저장됨: {args.out}")
    print(f"provenance: {provenance}")


if __name__ == "__main__":
    main()

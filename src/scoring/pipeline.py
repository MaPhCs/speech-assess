"""채점 체인 오케스트레이션 (CLAUDE.md §4.5): ①게이트 → ②소점수 → ③차원 → ④보정 → ⑤리포트.

llm_backend가 없으면(오프라인 테스트, API 키 미설정 등) content 차원은 명시적으로
건너뛰고 `missing_dims`에 기록한다 — 조용히 0점 처리하지 않는다(anti-goal §8-2).
그 경우 overall은 남은 차원들의 가중치 비율로 재정규화한다(전체 1.0로 나누면 부당하게
낮게 나오므로).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from src.extractors.content import ContentJudgeExtractor
from src.extractors.discourse import DiscourseExtractor
from src.extractors.fluency import FluencyTemporalExtractor
from src.ir.schema import IR
from src.llm.backend import LLMBackend
from src.scoring.calibrate import Calibrator, IdentityCalibrator
from src.scoring.gate import evaluate as gate_evaluate
from src.scoring.subscore import normalize

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_rubric(rubric_id: str = "opic_ih_v1") -> dict:
    path = REPO_ROOT / "configs" / "rubrics" / f"{rubric_id}.yaml"
    return yaml.safe_load(path.read_text())


def _dimension_score(dim_cfg: dict, features: dict[str, float]) -> float:
    if "features" in dim_cfg:
        subs = [
            normalize(features[f["name"]], f["lo"], f["hi"], f["dir"])
            for f in dim_cfg["features"]
        ]
        return sum(subs) / len(subs)
    if "judge" in dim_cfg:
        vals = [features[f"content.{c}"] for c in dim_cfg["judge"]["criteria"]]
        return sum(vals) / len(vals)
    raise ValueError(f"차원 {dim_cfg['id']!r}에 features도 judge도 없음")


def score_response(
    ir: IR,
    rubric: dict | None = None,
    llm_backend: LLMBackend | None = None,
    calibrator: Calibrator | None = None,
) -> dict:
    rubric = rubric if rubric is not None else load_rubric()
    calibrator = calibrator or IdentityCalibrator()

    gate_result = gate_evaluate(ir, rubric["validity"])
    if gate_result.status == "FAIL":
        return {
            "response_id": ir.response_id,
            "gate": gate_result.status,
            "gate_reasons": gate_result.reasons,
            "dims": None,
            "overall": None,
        }

    features: dict[str, float] = {}
    features.update(FluencyTemporalExtractor().extract(ir))
    features.update(DiscourseExtractor().extract(ir))

    judge_backend_name: str | None = None
    content_dim = next((d for d in rubric["dimensions"] if d["id"] == "content"), None)
    if content_dim is not None and llm_backend is not None:
        criteria = tuple(content_dim["judge"]["criteria"])
        features.update(ContentJudgeExtractor(llm_backend, criteria).extract(ir))
        judge_backend_name = llm_backend.name

    scorable_dims = [
        d for d in rubric["dimensions"] if "judge" not in d or judge_backend_name is not None
    ]
    missing_dims = [d["id"] for d in rubric["dimensions"] if d not in scorable_dims]

    dims = {d["id"]: _dimension_score(d, features) for d in scorable_dims}
    calibrated = calibrator.apply(dims, ir)

    total_weight = sum(d["weight"] for d in scorable_dims)
    overall = (
        sum(calibrated[d["id"]] * d["weight"] for d in scorable_dims) / total_weight
        if total_weight
        else None
    )

    return {
        "response_id": ir.response_id,
        "gate": gate_result.status,
        "gate_reasons": gate_result.reasons,
        "raw_features": features,
        "dims": dims,
        "dims_calibrated": calibrated,
        "missing_dims": missing_dims,
        "overall": overall,
        "provenance": {
            "calibrator": calibrator.provenance(),
            "judge_backend": judge_backend_name,
            "rubric_id": rubric["rubric_id"],
        },
    }

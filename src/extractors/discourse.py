"""담화(discourse) 추출기 — M4. `ir.units`(as_unit_en_v0)에서 두 지표를 뽑는다
(CLAUDE.md §4.4 opic_ih_v1 루브릭의 discourse_range 차원).

  - clauses_per_unit: 유닛당 평균 finite clause 수. §1-1 "문장→문단" 판단 근거 —
    단문만 연달아 말하면 1에 가깝고, 종속절을 섞어 쓰면 커진다.
  - tense_coverage: 응답 전체에서 쓰인 시제 종류 수 / 3 (past/present/future).
    루브릭 예시(lo=0.33, hi=1.0)가 정확히 이 정의와 맞아떨어짐(1/3 ≈ 0.33).

`ir.units_adapter`가 `as_unit_en_v0`가 아니면(예: 옛 잠정본) 명시적으로 실패한다 —
잠정본의 clauses/tense는 신뢰할 수 없는 placeholder라 그 값으로 점수를 내면 §8-2
"조용한 0"과 다를 바 없어진다.
"""
from __future__ import annotations

from src.extractors.base import ExtractorDependencyError
from src.ir.schema import IR

EXPECTED_ADAPTER = "as_unit_en_v0"
N_TENSES = 3  # past, present, future


class DiscourseExtractor:
    name = "discourse.as_unit"
    requires = {"units"}
    lang_scope = "en"

    def extract(self, ir: IR) -> dict[str, float]:
        if ir.units_adapter != EXPECTED_ADAPTER:
            raise ExtractorDependencyError(
                f"{ir.response_id}: units_adapter={ir.units_adapter!r} — "
                f"{EXPECTED_ADAPTER!r}가 아니면 discourse 지표를 신뢰할 수 없음"
            )
        if not ir.units:
            raise ExtractorDependencyError(f"{ir.response_id}: units가 비어있음")

        clauses_per_unit = sum(u.clauses for u in ir.units) / len(ir.units)

        all_tenses: set[str] = set()
        for u in ir.units:
            all_tenses.update(u.tense)
        tense_coverage = len(all_tenses) / N_TENSES

        return {
            "discourse.clauses_per_unit": clauses_per_unit,
            "discourse.tense_coverage": tense_coverage,
        }

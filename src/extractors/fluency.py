"""유창성(시간적) 추출기 — M2. IR-only(`requires: {"tokens", "pauses"}`), audio 불필요.

네 지표의 정의 (CLAUDE.md/IR-spec 어디에도 정확한 공식은 없어 M2에서 확정 — 근거는 각 함수
docstring에 적는다. 전부 "발화 구간"(speaking_span = 첫 토큰 시작 ~ 마지막 토큰 끝)을
기준으로 삼아 넷이 서로 일관된 분모를 쓰게 했다):

  - mlr_sec         : Mean Length of Run(초). ir.pauses로 끊기는 연속 발화 구간(run)의 평균 길이.
  - filler_per_min  : is_filler 토큰 수 / (speaking_span_sec/60).
  - pause_rate      : 쉼 시간 합 / speaking_span_sec (비율, 0~1). "rate"를 카운트가 아니라
                       비율로 해석 — filler_per_min과 이름을 겹치지 않게 구분.
  - articulation_rate: 전체 토큰 수 / articulation_time_sec(=speaking_span - 쉼 시간).
                       필러도 포함(운동적 발화 속도이지 내용어 속도가 아님).

M4가 진짜 as_unit_en을 넣기 전까지는 M1의 units_adapter가 잠정본이므로, 이 추출기는 의도적으로
`ir.units`를 전혀 참조하지 않는다 — units 대신 `ir.pauses`(이미 확정된 0.25s 임계값)만으로 run을
직접 구성한다. 그래야 M4의 units 재생성과 무관하게 이 추출기가 그대로 유지된다.
"""
from __future__ import annotations

from src.extractors.base import ExtractorDependencyError
from src.ir.schema import IR, Pause, Token


def _speaking_span(tokens: tuple[Token, ...]) -> tuple[float, float]:
    return tokens[0].t0, tokens[-1].t1


def _runs(tokens: tuple[Token, ...], pauses: tuple[Pause, ...]) -> list[tuple[float, float]]:
    """ir.pauses로 끊기는 연속 발화 구간(run)의 (start, end) 리스트."""
    pause_starts_at = {round(p.t0, 6) for p in pauses}
    runs: list[tuple[float, float]] = []
    run_start = tokens[0].t0
    for a, b in zip(tokens, tokens[1:]):
        if round(a.t1, 6) in pause_starts_at:
            runs.append((run_start, a.t1))
            run_start = b.t0
    runs.append((run_start, tokens[-1].t1))
    return runs


def compute_mlr_sec(tokens: tuple[Token, ...], pauses: tuple[Pause, ...]) -> float:
    runs = _runs(tokens, pauses)
    lengths = [end - start for start, end in runs]
    return sum(lengths) / len(lengths)


def compute_filler_per_min(tokens: tuple[Token, ...], speaking_span_sec: float) -> float:
    n_fillers = sum(1 for t in tokens if t.is_filler)
    return n_fillers / (speaking_span_sec / 60.0)


def compute_pause_rate(pauses: tuple[Pause, ...], speaking_span_sec: float) -> float:
    pause_time = sum(p.dur for p in pauses)
    return pause_time / speaking_span_sec


def compute_articulation_rate(
    tokens: tuple[Token, ...], pauses: tuple[Pause, ...], speaking_span_sec: float
) -> float:
    pause_time = sum(p.dur for p in pauses)
    articulation_time = speaking_span_sec - pause_time
    if articulation_time <= 0:
        raise ExtractorDependencyError(
            "articulation_time <= 0 — 쉼 시간이 발화 구간 전체를 덮음 (조용한 0 금지)"
        )
    return len(tokens) / articulation_time


class FluencyTemporalExtractor:
    name = "fluency.temporal"
    requires = {"tokens", "pauses"}
    lang_scope = "*"

    def extract(self, ir: IR) -> dict[str, float]:
        if not ir.tokens:
            raise ExtractorDependencyError(f"{ir.response_id}: tokens가 비어있음")

        span_start, span_end = _speaking_span(ir.tokens)
        speaking_span_sec = span_end - span_start
        if speaking_span_sec <= 0:
            raise ExtractorDependencyError(f"{ir.response_id}: speaking_span_sec <= 0")

        return {
            "fluency.mlr_sec": compute_mlr_sec(ir.tokens, ir.pauses),
            "fluency.filler_per_min": compute_filler_per_min(ir.tokens, speaking_span_sec),
            "fluency.pause_rate": compute_pause_rate(ir.pauses, speaking_span_sec),
            "fluency.articulation_rate": compute_articulation_rate(
                ir.tokens, ir.pauses, speaking_span_sec
            ),
        }

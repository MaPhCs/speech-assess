"""M1 잠정(placeholder) units 어댑터.

CLAUDE.md §10 결정 로그(2026-09-05): M1은 IR을 freeze하려면 `units`/`units_adapter` 필드를
채워야 하지만, `as_unit_en`의 실제 명세(§4.2/IR-spec §8 — spaCy 의존구문분석으로 finite clause
계산, tense 태깅)는 M4가 구현한다. 이 모듈은 §4.2 step 1(쉼 기반 경계)만 적용하는 잠정 규칙이다.

M4가 진짜 `as_unit_en_v0`를 만들면 이 모듈은 폐기하고, R1(불변성) 때문에 기존 IR을 고쳐 쓸 수
없으므로 캐시·fixture 전체를 재생성해야 한다 — 어댑터 이름 자체에 `_prelim`을 박아 두 결과를
절대 혼동하지 않게 한다.

규칙 (§4.2 step 1만 적용, step 2~5의 spaCy 의존 부분은 생략):
  - 쉼 >= 0.5s 지점을 유닛 경계로 삼는다.
  - clauses는 항상 1 (finite clause 계산 안 함 — M4 몫).
  - tense는 항상 빈 튜플 (형태소 태깅 안 함 — M4 몫).
"""
from __future__ import annotations

from src.ir.schema import Pause, Token, Unit

ADAPTER_NAME = "as_unit_en_v0_prelim"
UNIT_BOUNDARY_PAUSE_SEC = 0.5


def segment(tokens: list[Token], pauses: list[Pause]) -> list[Unit]:
    if not tokens:
        return []

    boundary_pause_indices = {
        i for i, p in enumerate(pauses) if p.dur >= UNIT_BOUNDARY_PAUSE_SEC
    }
    # 토큰 인덱스 기준으로 "이 토큰 다음에 경계 쉼이 온다"를 표시
    boundary_after_token: set[int] = set()
    for i, p in enumerate(pauses):
        if i in boundary_pause_indices:
            # p.t0 직전에 끝나는 토큰을 찾는다
            for tok in tokens:
                if abs(tok.t1 - p.t0) < 1e-6:
                    boundary_after_token.add(tok.i)
                    break

    units: list[Unit] = []
    start_idx = 0
    unit_no = 0
    for idx, tok in enumerate(tokens):
        is_last = idx == len(tokens) - 1
        if tok.i in boundary_after_token or is_last:
            end_idx = idx + 1  # 반개구간
            span = tokens[start_idx:end_idx]
            if span:
                unit_no += 1
                units.append(
                    Unit(
                        id=f"u{unit_no}",
                        type="AS-unit",
                        t0=span[0].t0,
                        t1=span[-1].t1,
                        token_range=(start_idx, end_idx),
                        clauses=1,
                        tense=(),
                    )
                )
            start_idx = end_idx

    return units


def assign_pause_loc(pauses: list[Pause], units: list[Unit]) -> list[Pause]:
    """유닛 경계에 걸치는 쉼은 inter_clause, 유닛 내부에 있는 쉼은 intra_clause."""
    boundary_times = {(u.t1) for u in units[:-1]} if len(units) > 1 else set()

    out: list[Pause] = []
    for p in pauses:
        loc = "inter_clause" if any(abs(p.t0 - bt) < 1e-6 for bt in boundary_times) else "intra_clause"
        out.append(Pause(t0=p.t0, t1=p.t1, dur=p.dur, loc=loc))
    return out

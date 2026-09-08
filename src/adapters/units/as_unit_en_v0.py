"""as_unit_en v0 — 규칙 기반 AS-unit 분할기 (CLAUDE.md §4.2 / IR-spec §8 확정 명세).

M1의 `as_unit_en_v0_prelim`(쉼 경계만 쓰는 잠정본)을 대체하는 M4의 실 구현.
R1(불변성) 때문에 이 어댑터로 새로 생성되는 IR부터 적용되고, 기존 캐시/fixture는
재생성이 필요하다 (CLAUDE.md §10, 2026-09-05 결정).

규칙 (§4.2, 순서대로 적용):
  1. 후보 경계: 쉼 ≥ 0.5s. 추가로 등위 접속사(and/but/so/then/because) 직전 쉼 ≥ 0.25s도 후보.
  2. spaCy 의존구문분석으로 각 후보 구간의 finite clause 수 계산
     (ROOT + finite advcl/ccomp/relcl/conj).
  3. finite 동사 없는 조각은 직전 유닛에 병합. 예외: 양쪽 쉼 ≥ 0.5s 고립 조각은 독립 인정.
  4. tense = spaCy morph Tense + will/be going to 규칙 → {past,present,future} 집합.
  5. 필러 토큰은 절 계산·접속사 판정에서 제외.

finite 판정 실무 메모 (spaCy 실측으로 확정, 2026-09-XX):
  ROOT 동사 자신의 VerbForm이 아니라 조동사(aux/auxpass)가 finiteness를 나르는 경우가 흔하다
  ("will go": go=VerbForm:Inf, will=VerbForm:Fin / "was going": going=VerbForm:Part,
  was=Tense:Past,VerbForm:Fin). 그래서 헤드 자신 또는 그 aux 자식의 VerbForm=Fin을 본다.
  tense도 같은 이유로 헤드 자신 → aux 자식 순으로 Tense 형태소를 찾는다.
  future 표지(will/shall, be going to)는 다른 시제 신호보다 우선한다 — "was going to"처럼
  표면 시제가 past여도 화자의 의도된 시간지시는 미래라고 보는 게 discourse.tense_coverage의
  취지에 더 맞음(§1의 "현재→3시제" 판단 근거).

알려진 한계 (§4.2 그대로): 무쉼 연결절 과소분할 → 유닛 길이 지표 과대평가 가능성.
검증(F1 vs S&I 수동 전사)은 M6에서.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from src.ir.schema import Pause, Token, Unit

ADAPTER_NAME = "as_unit_en_v0"

STRONG_PAUSE_SEC = 0.5
WEAK_PAUSE_SEC = 0.25
COORD_CONJ = {"and", "but", "so", "then", "because"}
CLAUSE_DEPS = {"ROOT", "advcl", "ccomp", "relcl", "conj"}
FUTURE_MODALS = {"will", "shall"}
BE_LEMMAS = {"be", "am", "is", "are", "was", "were", "being", "been"}

# M6 F1 실험용 스위치(2026-09-08) — 기본은 §4.2 명세 그대로 True.
# scripts/units_f1_wordindex.py가 이 플래그를 False로 바꿔가며 재측정한다.
ALLOW_ISOLATED_FRAGMENTS = True


@lru_cache(maxsize=1)
def _nlp():
    import spacy

    return spacy.load("en_core_web_sm")


def _clean(text: str) -> str:
    return text.strip().lower().strip(".,!?;:")


@dataclass
class _Segment:
    start: int  # tokens 인덱스, 반개구간
    end: int
    pause_before: Pause | None
    pause_after: Pause | None


def _split_candidates(tokens: tuple[Token, ...], pauses: tuple[Pause, ...]) -> list[_Segment]:
    by_end_time = {round(t.t1, 6): t for t in tokens}
    by_start_time = {round(t.t0, 6): t for t in tokens}

    boundary_pause: dict[int, Pause] = {}  # token.i(직전 토큰) -> 경계를 만든 쉼
    for p in pauses:
        prev_tok = by_end_time.get(round(p.t0, 6))
        next_tok = by_start_time.get(round(p.t1, 6))
        if prev_tok is None or next_tok is None:
            continue
        is_strong = p.dur >= STRONG_PAUSE_SEC
        is_weak_conj = p.dur >= WEAK_PAUSE_SEC and _clean(next_tok.text) in COORD_CONJ
        if is_strong or is_weak_conj:
            boundary_pause[prev_tok.i] = p

    segments: list[_Segment] = []
    start = 0
    pause_before: Pause | None = None
    for idx, tok in enumerate(tokens):
        is_last = idx == len(tokens) - 1
        if tok.i in boundary_pause or is_last:
            pause_after = boundary_pause.get(tok.i)  # None이면 응답 끝
            segments.append(_Segment(start, idx + 1, pause_before, pause_after))
            start = idx + 1
            pause_before = pause_after
    return segments


def _is_finite(tok) -> bool:
    if "Fin" in tok.morph.get("VerbForm"):
        return True
    return any(
        c.dep_ in ("aux", "auxpass") and "Fin" in c.morph.get("VerbForm") for c in tok.children
    )


def _tense_of(tok) -> str | None:
    aux_lemmas = [c.lemma_.lower() for c in tok.children if c.dep_ == "aux"]
    if any(a in FUTURE_MODALS for a in aux_lemmas):
        return "future"
    if tok.lemma_ == "go" and any(c.dep_ == "xcomp" for c in tok.children) and any(
        a in BE_LEMMAS for a in aux_lemmas
    ):
        return "future"  # "be going to VERB"

    tense = tok.morph.get("Tense")
    if not tense:
        for c in tok.children:
            if c.dep_ in ("aux", "auxpass"):
                tense = c.morph.get("Tense")
                if tense:
                    break
    if not tense:
        return None
    return "past" if "Past" in tense else ("present" if "Pres" in tense else None)


def _analyze_text(text: str) -> tuple[int, set[str]]:
    if not text.strip():
        return 0, set()
    doc = _nlp()(text)
    clauses = 0
    tenses: set[str] = set()
    for tok in doc:
        if tok.pos_ in ("VERB", "AUX") and tok.dep_ in CLAUSE_DEPS and _is_finite(tok):
            clauses += 1
            t = _tense_of(tok)
            if t:
                tenses.add(t)
    return clauses, tenses


def segment(tokens: tuple[Token, ...], pauses: tuple[Pause, ...]) -> list[Unit]:
    if not tokens:
        return []

    filler_idx = {t.i for t in tokens if t.is_filler}
    candidates = _split_candidates(tokens, pauses)

    units: list[Unit] = []
    unit_no = 0
    for seg in candidates:
        span = tokens[seg.start : seg.end]
        text = " ".join(t.text for t in span if t.i not in filler_idx)
        clauses, tenses = _analyze_text(text)

        isolated = ALLOW_ISOLATED_FRAGMENTS and (
            seg.pause_before is not None
            and seg.pause_before.dur >= STRONG_PAUSE_SEC
            and seg.pause_after is not None
            and seg.pause_after.dur >= STRONG_PAUSE_SEC
        )

        if clauses == 0 and not isolated and units:
            # 직전 유닛에 병합 (§4.2 step3) — clauses/tense는 0이라 더할 게 없고 범위만 확장
            prev = units[-1]
            units[-1] = Unit(
                id=prev.id,
                type=prev.type,
                t0=prev.t0,
                t1=span[-1].t1,
                token_range=(prev.token_range[0], seg.end),
                clauses=prev.clauses,
                tense=prev.tense,
            )
            continue

        unit_no += 1
        units.append(
            Unit(
                id=f"u{unit_no}",
                type="AS-unit",
                t0=span[0].t0,
                t1=span[-1].t1,
                token_range=(seg.start, seg.end),
                clauses=clauses,
                tense=tuple(sorted(tenses)),
            )
        )

    return units


def assign_pause_loc(pauses: tuple[Pause, ...], units: list[Unit]) -> list[Pause]:
    """유닛 경계에 걸치는 쉼은 inter_clause, 유닛 내부에 있는 쉼은 intra_clause."""
    boundary_times = {u.t1 for u in units[:-1]} if len(units) > 1 else set()
    out: list[Pause] = []
    for p in pauses:
        loc = "inter_clause" if any(abs(p.t0 - bt) < 1e-6 for bt in boundary_times) else "intra_clause"
        out.append(Pause(t0=p.t0, t1=p.t1, dur=p.dur, loc=loc))
    return out

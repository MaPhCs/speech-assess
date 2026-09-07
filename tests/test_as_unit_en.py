"""as_unit_en_v0 어댑터 테스트. spaCy(en_core_web_sm)만 있으면 오디오/GPU 없이 실행 가능."""
from src.adapters.units.as_unit_en_v0 import segment
from src.ir.schema import Pause, Token


def _toks(words: list[str], gap: float = 0.02, dur: float = 0.3) -> tuple[Token, ...]:
    """words를 시간순으로 이어붙여 Token 튜플을 만든다. 기본 gap은 쉼 임계값(0.25s) 미만."""
    out = []
    t = 0.0
    for i, w in enumerate(words):
        out.append(Token(i=i, text=w, t0=round(t, 3), t1=round(t + dur, 3), conf=0.9, is_filler=False))
        t += dur + gap
    return tuple(out)


def _pause_between(tokens: tuple[Token, ...], after_idx: int, dur: float) -> Pause:
    a, b = tokens[after_idx], tokens[after_idx + 1]
    new_t0 = a.t1
    new_t1 = round(new_t0 + dur, 3)
    return Pause(t0=new_t0, t1=new_t1, dur=dur, loc="unknown")


def _shift_from(tokens: tuple[Token, ...], from_idx: int, new_start: float) -> tuple[Token, ...]:
    """from_idx부터 끝까지, new_start에서 다시 이어지도록 토큰들을 민다 (쉼 삽입용)."""
    shift = new_start - tokens[from_idx].t0
    out = list(tokens[:from_idx])
    for t in tokens[from_idx:]:
        out.append(Token(i=t.i, text=t.text, t0=round(t.t0 + shift, 3), t1=round(t.t1 + shift, 3),
                          conf=t.conf, is_filler=t.is_filler))
    return tuple(out)


# --- 기본: 쉼 없이 등위접속사로 이어진 두 절 → 한 유닛, finite clause 2개 ---

def test_single_segment_two_clauses_present_tense():
    tokens = _toks(["I", "go", "to", "Japan", "and", "I", "eat", "ramen", "."])
    units = segment(tokens, pauses=())
    assert len(units) == 1
    assert units[0].clauses == 2
    assert units[0].tense == ("present",)
    assert units[0].token_range == (0, len(tokens))


# --- 강한 쉼(>=0.5s)이 유닛 경계를 만든다 ---

def test_strong_pause_splits_into_two_units():
    part1 = _toks(["I", "go", "to", "Japan"])
    part2_raw = _toks(["I", "eat", "ramen"])
    pause = _pause_between(part1 + part2_raw, len(part1) - 1, 0.6)
    part2 = _shift_from(part1 + part2_raw, len(part1), pause.t1)
    tokens = tuple(Token(i=idx, text=t.text, t0=t.t0, t1=t.t1, conf=t.conf, is_filler=t.is_filler)
                    for idx, t in enumerate(part1 + part2[len(part1):]))

    units = segment(tokens, pauses=(pause,))
    assert len(units) == 2
    assert units[0].clauses == 1
    assert units[1].clauses == 1


# --- future 표지: will + 동사원형 ---

def test_will_future_modal():
    tokens = _toks(["I", "will", "go", "to", "Japan", "."])
    units = segment(tokens, pauses=())
    assert len(units) == 1
    assert units[0].clauses == 1
    assert units[0].tense == ("future",)


# --- future 표지: be going to ---

def test_be_going_to_future():
    tokens = _toks(["I", "was", "going", "to", "visit", "but", "I", "changed", "my", "mind", "."])
    units = segment(tokens, pauses=())
    assert len(units) == 1
    assert units[0].clauses == 2
    assert "future" in units[0].tense
    assert "past" in units[0].tense  # "changed"


# --- finite 동사 없는 조각은 직전 유닛에 병합 (고립 아닌 경우) ---

def test_non_finite_fragment_merges_into_previous():
    part1 = _toks(["I", "went", "there"])
    frag = _toks(["yeah"])
    pause = _pause_between(part1 + frag, len(part1) - 1, 0.6)
    frag_shifted = _shift_from(part1 + frag, len(part1), pause.t1)
    tokens = tuple(
        Token(i=idx, text=t.text, t0=t.t0, t1=t.t1, conf=t.conf, is_filler=t.is_filler)
        for idx, t in enumerate(part1 + frag_shifted[len(part1):])
    )

    units = segment(tokens, pauses=(pause,))
    assert len(units) == 1  # "yeah" 조각이 독립 유닛이 아니라 병합됨
    assert units[0].token_range == (0, len(tokens))
    assert units[0].clauses == 1  # "went"만 카운트, "yeah"는 0 기여


# --- 양쪽 강한 쉼으로 고립된 조각은 finite 동사 없어도 독립 유닛 ---

def test_isolated_fragment_with_pauses_on_both_sides_stays_independent():
    part1 = _toks(["I", "went", "there"])
    frag = _toks(["well"])
    part2 = _toks(["I", "liked", "it"])
    all_tok = part1 + frag + part2

    p1 = _pause_between(all_tok, len(part1) - 1, 0.6)
    frag_shifted = _shift_from(all_tok, len(part1), p1.t1)
    p2 = _pause_between(frag_shifted, len(part1), 0.6)
    part2_shifted = _shift_from(frag_shifted, len(part1) + 1, p2.t1)

    tokens = tuple(
        Token(i=idx, text=t.text, t0=t.t0, t1=t.t1, conf=t.conf, is_filler=t.is_filler)
        for idx, t in enumerate(part2_shifted)
    )

    units = segment(tokens, pauses=(p1, p2))
    assert len(units) == 3
    assert units[1].clauses == 0  # "well" 그대로 독립 유닛으로 남음

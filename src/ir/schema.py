"""
IR pydantic 스키마 (docs/IR-spec-v1.0.md §2 계약의 코드 구현).

두 계층으로 나뉜다 (Fable 5.1 M1 리뷰 제안, CLAUDE.md §10):
  - IRDraft: 생성 중 점진적으로 채워지는 mutable 컨테이너. 소비자(Extractor)는 절대 보지 않는다.
  - IR: `IR.freeze(draft)`로만 만들어지는 frozen 모델. R1(불변성)을 타입 레벨에서 강제한다.

R1 강제 방식: 모든 서브모델에 개별로 frozen=True를 준다 — pydantic v2는 frozen이 자식 모델로
자동 전파되지 않으므로, 최상위 IR에만 걸면 `ir.audio.snr_db = 999` 같은 우회가 가능해진다.
list 대신 tuple을 쓰는 것도 같은 이유: frozen 모델이어도 list 필드는 append/pop이 가능해
불변성이 샌다.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class PromptBlock(BaseModel):
    model_config = _FROZEN
    id: str
    text: str
    task_type: str
    target_level: str


class AudioBlock(BaseModel):
    model_config = _FROZEN
    path: str
    sha256: str
    duration_sec: float
    sr: int
    snr_db: float
    clipping_ratio: float


class AsrBlock(BaseModel):
    model_config = _FROZEN
    engine: str
    align: str
    mean_conf: float


class Token(BaseModel):
    model_config = _FROZEN
    i: int
    text: str
    t0: float
    t1: float
    conf: float
    is_filler: bool


# IR-spec §3: 전체 허용값 목록이 명시돼 있지 않아 M1에서 확정 (Fable 5.1 M1 리뷰 §1).
# units 부재/미적용 시 "unknown". 그 외엔 유닛 경계 여부로 inter/intra_clause 판정.
PauseLoc = Literal["inter_clause", "intra_clause", "unknown"]


class Pause(BaseModel):
    model_config = _FROZEN
    t0: float
    t1: float
    dur: float
    loc: PauseLoc


class FramesBlock(BaseModel):
    model_config = _FROZEN
    step: float
    store: Literal["sidecar"]
    path: str
    sha256: str
    arrays: tuple[str, ...]


class Unit(BaseModel):
    model_config = _FROZEN
    id: str
    type: str
    t0: float
    t1: float
    # IR-spec §3 예시는 [0, 14] 형태만 보이고 폐/반개구간 여부가 불명 — 반개구간(Python 슬라이스,
    # tokens[token_range[0]:token_range[1]])으로 확정 (Fable 5.1 M1 리뷰 §1).
    token_range: tuple[int, int]
    clauses: int
    tense: tuple[Literal["past", "present", "future"], ...]


SpeakerRefSrc = Literal["self_session", "rolling_10_sessions"]


class SpeakerRef(BaseModel):
    model_config = _FROZEN
    f0_median_hz: float
    f0_iqr_st: float
    src: SpeakerRefSrc


class IR(BaseModel):
    """생성 완료 후 불변(R1). 유일한 생성 경로는 `IR.freeze()` — 직접 생성자를 호출하지 않는다."""

    model_config = _FROZEN

    # Literal로 좁혀 오탈자로 버전이 슬쩍 바뀌는 사고를 막는다 (anti-goal §8-7 지원).
    ir_version: Literal["1.0"]
    response_id: str
    created_at: str
    lang: str

    prompt: PromptBlock
    audio: AudioBlock
    asr: AsrBlock
    tokens: tuple[Token, ...]
    pauses: tuple[Pause, ...]
    frames: FramesBlock
    units_adapter: str
    units: tuple[Unit, ...]
    speaker_ref: SpeakerRef

    @classmethod
    def freeze(cls, draft: "IRDraft") -> "IR":
        """IRDraft → IR. 이 메서드가 유일한 IR 생성 지점이다 (§3 생성 순서: ... → sha256 → freeze)."""
        return cls.model_validate(draft.__dict__)


class IRDraft:
    """생성 파이프라인이 단계별로 채우는 mutable 컨테이너. IR과 필드 이름을 그대로 맞춘다."""

    def __init__(self) -> None:
        self.ir_version: str | None = None
        self.response_id: str | None = None
        self.created_at: str | None = None
        self.lang: str | None = None
        self.prompt: PromptBlock | None = None
        self.audio: AudioBlock | None = None
        self.asr: AsrBlock | None = None
        self.tokens: list[Token] = []
        self.pauses: list[Pause] = []
        self.frames: FramesBlock | None = None
        self.units_adapter: str | None = None
        self.units: list[Unit] = []
        self.speaker_ref: SpeakerRef | None = None

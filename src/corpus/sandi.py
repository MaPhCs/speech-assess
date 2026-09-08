"""S&I Corpus 2025 참조 자료 파서 (M6). `~/sandi_workspace/`는 읽기 전용으로만 참조한다 —
HANDOFF.md §3: "코퍼스는 읽기 전용 데이터 소스로만 참조. speech-assess 환경을 SANDI
환경(conda) 위에 얹지 말 것." 여기서는 파일 포맷만 파싱하지 SANDI의 conda 환경/코드는
전혀 쓰지 않는다.

포맷은 reference-materials/*/README.txt에 문서화돼 있음:
  - flist: "fileID\\t상대경로"
  - STM:   "fileID channel speakerID t0 t1 <tags> text" (";;"로 시작하는 줄은 헤더/카테고리 정의)
  - marks: "submissionID\\t점수(0-6, 0.5단위)"

fileID → submissionID 변환: "SI114J-00011-P10005" → "SI114J-00011" (파트 코드 "-P<숫자>"
바로 앞까지가 submission ID — dev-sla-P1/P3/P4/P5 flist 샘플로 확인함, 2026-09-08).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SANDI_ROOT = Path.home() / "sandi_workspace"
REF_DIR = SANDI_ROOT / "reference-materials"

_PART_SUFFIX_RE = re.compile(r"-P\d+$")


@dataclass(frozen=True)
class StmSegment:
    file_id: str
    t0: float
    t1: float
    text: str


def parse_flist(path: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        file_id, rel_path = line.split("\t")
        out[file_id] = SANDI_ROOT / rel_path
    return out


def parse_stm(path: Path) -> dict[str, list[StmSegment]]:
    out: dict[str, list[StmSegment]] = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith(";;"):
            continue
        file_id, _channel, _speaker, t0, t1, rest = line.split(" ", 5)
        text = rest.split(">", 1)[1].strip() if ">" in rest else rest.strip()
        out.setdefault(file_id, []).append(StmSegment(file_id, float(t0), float(t1), text))
    return out


def parse_marks(path: Path) -> dict[str, float]:
    out: dict[str, float] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        sub_id, mark = line.split("\t")
        out[sub_id] = float(mark)
    return out


def submission_id_from_file_id(file_id: str) -> str:
    m = _PART_SUFFIX_RE.search(file_id)
    if not m:
        raise ValueError(f"파트 코드(-P<숫자>)를 못 찾음: {file_id!r}")
    return file_id[: m.start()]

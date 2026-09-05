"""configs/fillers.*.yaml 로더. IR-spec §10: 필러 사전 소유는 정렬 계층."""
from __future__ import annotations

from pathlib import Path

import yaml


def load_filler_set(path: Path) -> set[str]:
    data = yaml.safe_load(path.read_text())
    return {w.lower() for w in data.get("fillers", [])}


def is_filler(word_text: str, filler_set: set[str]) -> bool:
    return word_text.strip().lower().strip(".,!?;:") in filler_set

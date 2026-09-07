"""configs/pipeline.yaml 로더 — 쉼 임계값, LLM 백엔드 설정 등 전역 설정의 단일 진입점."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def load_pipeline_config() -> dict:
    return yaml.safe_load((REPO_ROOT / "configs" / "pipeline.yaml").read_text())

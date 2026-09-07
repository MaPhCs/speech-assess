"""configs/pipeline.yaml의 llm.backend 설정으로 LLMBackend 인스턴스를 만든다 — "API/로컬
교체형"(CLAUDE.md §4.3)의 실제 스위치 지점."""
from __future__ import annotations

from src.config import load_pipeline_config
from src.llm.backend import LLMBackend


def load_llm_backend(config: dict | None = None) -> LLMBackend:
    cfg = config or load_pipeline_config()["llm"]
    backend = cfg["backend"]

    if backend == "api":
        from src.llm.api_anthropic import AnthropicBackend

        return AnthropicBackend()
    if backend == "local":
        from src.llm.local_exaone import ExaoneLocalBackend

        return ExaoneLocalBackend()

    raise ValueError(f"알 수 없는 llm.backend: {backend!r} (api|local만 지원)")

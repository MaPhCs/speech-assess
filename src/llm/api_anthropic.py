"""Anthropic API 백엔드 (CLAUDE.md §4.3/§6: 기본 백엔드, 2026-09-03 확정).

API 키는 .env의 ANTHROPIC_API_KEY에서 읽는다 (환경변수로 이미 로드돼 있다고 가정 —
python-dotenv 등으로 export하거나 `set -a; source .env; set +a` 후 실행).

API 드리프트 메모 (2026-09-07, claude-api 스킬로 확인 — CLAUDE.md §10 결정 로그 참고):
  - Sonnet 5/Opus 5/Fable 5 계열은 temperature/top_p/top_k가 전부 제거되어 지정 시 400을
    반환한다("Removed - 400"). §4.3의 "temperature=0" 규칙은 이 백엔드에는 이제 적용 불가 —
    Protocol 시그니처는 유지하되(local 백엔드는 여전히 의미 있음) 여기선 무시한다.
  - "JSON 스키마 강제"는 프롬프트에 스키마를 적어 부탁하는 대신 `output_config.format`
    (type: json_schema)을 쓴다 — 서버가 첫 텍스트 블록이 스키마에 맞는 유효 JSON임을 보장한다.
"""
from __future__ import annotations

import os

import anthropic


class AnthropicBackend:
    name = "api.anthropic"

    def __init__(self, model: str = "claude-sonnet-5", api_key: str | None = None) -> None:
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY가 없음 — .env를 로드했는지 확인 (조용한 0 금지)")
        self.model = model
        self._client = anthropic.Anthropic(api_key=key)

    def complete(
        self, system: str, user: str, schema: dict | None = None, temperature: float = 0.0
    ) -> str:
        # temperature: 이 모델 세대는 지원 안 함(위 docstring) — 의도적으로 전달하지 않음.
        kwargs: dict = {}
        if schema is not None:
            kwargs["output_config"] = {"format": {"type": "json_schema", "schema": schema}}

        resp = self._client.messages.create(
            model=self.model,
            max_tokens=1024,
            system=system,
            messages=[{"role": "user", "content": user}],
            **kwargs,
        )
        return "".join(block.text for block in resp.content if block.type == "text")

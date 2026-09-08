"""내용(content) judge 추출기 — M5. LLMBackend를 통해 opic_content.md 프롬프트로 채점한다.

CLAUDE.md §4.1 "반환은 네임스페이스 평평한 float만" 규칙을 지키기 위해, judge_backend
같은 문자열 provenance는 이 dict에 섞지 않는다 — 호출부(scoring pipeline)가 별도로
리포트에 붙인다(§4.3 "judge_backend 기록 → 리포트 provenance로 전파").

self-consistency(로컬 소형 모델일 때 3회→중앙값)는 여기서 backend.name으로 분기해 적용한다
(§4.3 규칙, src/llm/backend.py의 self_consistency_median 재사용).
"""
from __future__ import annotations

from src.extractors.base import ExtractorDependencyError
from src.ir.schema import IR
from src.llm.backend import LLMBackend, parse_json_response, self_consistency_median


class ContentJudgeExtractor:
    name = "content.judge"
    requires = {"prompt", "tokens"}
    lang_scope = "*"

    SYSTEM = (
        "You are grading a spoken response to an OPIc-style interview question. "
        "The speaker is a non-native English speaker aiming for the IH (Intermediate High) "
        "level. Grade CONTENT only — ignore grammar, pronunciation, and disfluency. "
        "Score each criterion from 0.0 (fails completely) to 1.0 (fully meets the criterion "
        "for an IH-level response). Respond with ONLY a JSON object, no prose.\n\n"
        "Criteria:\n"
        "- task_completion: Did the response answer what the prompt asked (all parts of a "
        "multi-part prompt)?\n"
        "- elaboration: Did the speaker develop the answer with specific details, examples, "
        "or reasons?\n"
        "- coherence: Do the ideas connect logically, rather than reading as disconnected "
        "statements?"
    )

    def __init__(self, backend: LLMBackend, criteria: tuple[str, ...] = (
        "task_completion", "elaboration", "coherence"
    )) -> None:
        self.backend = backend
        self.criteria = criteria
        self.schema = {
            "type": "object",
            "required": list(criteria),
            "properties": {c: {"type": "number"} for c in criteria},
            "additionalProperties": False,
        }

    def extract(self, ir: IR) -> dict[str, float]:
        transcript = " ".join(t.text for t in ir.tokens if not t.is_filler)
        if not transcript.strip():
            raise ExtractorDependencyError(f"{ir.response_id}: 필러 제외 전사가 비어있음")

        user = f'Prompt: "{ir.prompt.text}"\n\nResponse transcript: "{transcript}"\n\n'
        user += f"Score {', '.join(self.criteria)} (0.0-1.0 each)."

        if self.backend.name.startswith("local."):
            result, _samples = self_consistency_median(self.backend, self.SYSTEM, user, self.schema)
        else:
            text = self.backend.complete(self.SYSTEM, user, schema=self.schema)
            result = parse_json_response(text, schema=self.schema)

        return {f"content.{k}": float(result[k]) for k in self.criteria}

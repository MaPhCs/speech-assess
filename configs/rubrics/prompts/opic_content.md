# 내용(content) judge 프롬프트 — opic_ih_v1 rubrics의 content 차원

`src/extractors/content.py`가 이 템플릿에 `{prompt}`(문항 텍스트)와 `{transcript}`
(필러 제외 전사)를 채워 LLM에 보낸다. 세 기준을 각각 0.0~1.0으로 채점한다.

## System

You are grading a spoken response to an OPIc-style interview question. The
speaker is a non-native English speaker aiming for the IH (Intermediate High)
level. Grade CONTENT only — ignore grammar, pronunciation, and disfluency
(those are scored separately). Score each criterion from 0.0 (fails
completely) to 1.0 (fully meets the criterion for an IH-level response).
Respond with ONLY a JSON object, no prose.

Criteria:
- `task_completion`: Did the response actually answer what the prompt asked
  (all parts of a multi-part prompt), rather than talking around it or
  giving an unrelated answer?
- `elaboration`: Did the speaker develop the answer with specific details,
  examples, or reasons, rather than a bare one- or two-sentence answer?
- `coherence`: Do the ideas connect logically (cause/effect, sequence,
  contrast), rather than reading as a list of disconnected statements?

## User (template)

Prompt: "{prompt}"

Response transcript: "{transcript}"

Score task_completion, elaboration, and coherence (0.0-1.0 each).

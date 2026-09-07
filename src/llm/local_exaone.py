"""EXAONE 3.5 7.8B 로컬 백엔드 (bitsandbytes 4bit, CLAUDE.md §4.3 옵션 백엔드).

스파이크 테스트 결론 (2026-09-07, scripts/spike_test_exaone_bnb.py):
  - HF 리포의 커밋 553ea25("Update ... for Transformers v5")가 configuration_exaone.py를
    신형 rope API(RopeParameters, transformers v5+)로 바꿔서 우리 4.57.6과 안 맞음.
    그 직전 커밋(MODEL_REVISION)으로 고정하면 메인 venv 그대로 동작 — 별도 venv 불필요.
  - device_map="auto" + BitsAndBytesConfig(load_in_4bit=True)로 로드하면 샤드 단위로
    스트리밍 양자화되어 CPU RAM 피크가 크지 않음(실측 ~6GB, WSL2 15GB 한도 안에서 안전).
  - VRAM: 할당 5.6GB / 예약 8.3GB (CLAUDE.md §6 추정 5-6GB와 일치).
  - 최초 로드시 fp16 원본(~15GB) 다운로드로 20분 안팎 소요(네트워크 병목). 이후 캐시 재사용.

로딩이 무거우므로 지연 로드(lazy) — 인스턴스 생성만으로는 모델을 안 당긴다.
"""
from __future__ import annotations

import torch


class ExaoneLocalBackend:
    name = "local.exaone-3.5-7.8b-q4"

    MODEL_ID = "LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct"
    MODEL_REVISION = "496aef0"  # transformers v5 이전 커밋 고정 (위 docstring 참고)

    def __init__(self, device: str = "cuda") -> None:
        self.device = device
        self._model = None
        self._tokenizer = None

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

        bnb_config = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_compute_dtype=torch.float16,
            bnb_4bit_quant_type="nf4",
        )
        self._tokenizer = AutoTokenizer.from_pretrained(
            self.MODEL_ID, revision=self.MODEL_REVISION, trust_remote_code=True
        )
        self._model = AutoModelForCausalLM.from_pretrained(
            self.MODEL_ID,
            revision=self.MODEL_REVISION,
            quantization_config=bnb_config,
            device_map="auto",
            trust_remote_code=True,
        )

    def complete(
        self, system: str, user: str, schema: dict | None = None, temperature: float = 0.0
    ) -> str:
        self._ensure_loaded()

        user_prompt = user
        if schema is not None:
            user_prompt += (
                f"\n\nRespond with ONLY a single JSON object matching this schema, "
                f"no prose, no markdown fences:\n{schema}"
            )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt},
        ]
        input_ids = self._tokenizer.apply_chat_template(
            messages, return_tensors="pt", add_generation_prompt=True
        ).to(self._model.device)

        do_sample = temperature > 0.0
        output = self._model.generate(
            input_ids,
            max_new_tokens=512,
            do_sample=do_sample,
            temperature=temperature if do_sample else None,
        )
        return self._tokenizer.decode(
            output[0][input_ids.shape[-1] :], skip_special_tokens=True
        )

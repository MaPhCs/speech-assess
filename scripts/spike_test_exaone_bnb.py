#!/usr/bin/env python
"""M3 스파이크 테스트: transformers+bnb로 EXAONE-3.5-7.8B-Instruct 4bit 로드가
WSL2 15GB RAM 안에서 실제로 되는지 확인. 정식 코드 아님 — 결과 보고 local_exaone.py 설계.
"""
import sys
import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

MODEL_ID = "LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct"
# 리포의 "553ea25" 커밋이 "Update ... for Transformers v5"로 configuration_exaone.py를
# RopeParameters(신형 rope API, transformers v5+)에 맞게 바꿔서 우리 4.57.6과 안 맞는다.
# 그 직전 커밋(transformers v5 이전)으로 고정한다.
MODEL_REVISION = "496aef0"

print(f"[{time.strftime('%H:%M:%S')}] 다운로드/로드 시작: {MODEL_ID}", flush=True)

bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_compute_dtype=torch.float16,
    bnb_4bit_quant_type="nf4",
)

t0 = time.time()
tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=MODEL_REVISION, trust_remote_code=True)
model = AutoModelForCausalLM.from_pretrained(
    MODEL_ID,
    revision=MODEL_REVISION,
    quantization_config=bnb_config,
    device_map="auto",
    trust_remote_code=True,
)
print(f"[{time.strftime('%H:%M:%S')}] 로드 완료, {time.time()-t0:.1f}s", flush=True)

print("VRAM allocated (GB):", torch.cuda.memory_allocated() / 1e9, flush=True)
print("VRAM reserved (GB):", torch.cuda.memory_reserved() / 1e9, flush=True)

messages = [{"role": "user", "content": "Say hello in one short sentence."}]
input_ids = tokenizer.apply_chat_template(messages, return_tensors="pt", add_generation_prompt=True).to(model.device)

t1 = time.time()
output = model.generate(input_ids, max_new_tokens=30, do_sample=False)
text = tokenizer.decode(output[0][input_ids.shape[-1]:], skip_special_tokens=True)
print(f"[{time.strftime('%H:%M:%S')}] 생성 완료, {time.time()-t1:.1f}s", flush=True)
print("출력:", repr(text), flush=True)
print("VRAM allocated after generate (GB):", torch.cuda.memory_allocated() / 1e9, flush=True)

sys.exit(0)

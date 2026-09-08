"""① 유효성 게이트 (CLAUDE.md §4.5): ir → PASS | DEGRADED | FAIL.

DEGRADED 트리거 기준은 문서에 명시가 없어 M5에서 확정한다 (2026-09-08, CLAUDE.md §10):
  - FAIL: validity의 min_duration_sec/min_tokens/min_asr_conf 중 하나라도 미달
    → 점수 없이 진단만(§4.5 "FAIL이면 점수 없이 진단만")
  - DEGRADED: FAIL은 아니지만 SNR<15dB(scripts/check_baseline.py의 "SNR낮음" 기준과
    동일하게 재사용) 또는 클리핑>0% → 점수는 내되 리포트에 경고
  - PASS: 그 외
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from src.ir.schema import IR

GateStatus = Literal["PASS", "DEGRADED", "FAIL"]

DEGRADED_SNR_DB = 15.0  # scripts/check_baseline.py와 동일 기준 재사용


@dataclass
class GateResult:
    status: GateStatus
    reasons: list[str]


def evaluate(ir: IR, validity: dict) -> GateResult:
    fail_reasons: list[str] = []
    if ir.audio.duration_sec < validity["min_duration_sec"]:
        fail_reasons.append(
            f"duration_sec={ir.audio.duration_sec:.1f} < min {validity['min_duration_sec']}"
        )
    if len(ir.tokens) < validity["min_tokens"]:
        fail_reasons.append(f"n_tokens={len(ir.tokens)} < min {validity['min_tokens']}")
    if ir.asr.mean_conf < validity["min_asr_conf"]:
        fail_reasons.append(
            f"asr.mean_conf={ir.asr.mean_conf:.2f} < min {validity['min_asr_conf']}"
        )
    if fail_reasons:
        return GateResult("FAIL", fail_reasons)

    degraded_reasons: list[str] = []
    if ir.audio.snr_db < DEGRADED_SNR_DB:
        degraded_reasons.append(f"snr_db={ir.audio.snr_db:.1f} < {DEGRADED_SNR_DB}")
    if ir.audio.clipping_ratio > 0:
        degraded_reasons.append(f"clipping_ratio={ir.audio.clipping_ratio:.4f} > 0")
    if degraded_reasons:
        return GateResult("DEGRADED", degraded_reasons)

    return GateResult("PASS", [])

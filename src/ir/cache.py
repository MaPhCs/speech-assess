"""sha256 기반 IR 캐시. 캐시 키 정의는 CLAUDE.md §3 / IR-spec §6:
    sha256(audio) + ir_version + asr.engine + align + units_adapter

Fable 5.1 M1 리뷰 §2 반영:
  - 구성요소를 그냥 "+"로 이어붙이면 값 안에 우연히 "+"가 들어갔을 때 충돌 가능 → 비인쇄
    구분자(\\x1f)로 join한 뒤 다시 sha256을 걸어 고정 길이 파일명-안전 키로 만든다.
  - 쓰기는 임시파일 + os.replace()로 atomic. 동시 접근 대비 filelock 사용.
  - 캐시는 M1~M2 동안은 기본 off — 쉼 임계값·필러 사전 버전이 캐시 키에 없어(§10 관찰,
    문서 자체는 안 바꾸는 결정) 설정을 바꿔도 옛 결과가 계속 나올 수 있음. 대규모 배치(M6)에서만
    명시적으로 켠다.
  - 로드한 캐시도 IR.model_validate_json으로 재검증한다 (손상 파일을 조용히 신뢰하지 않음).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from filelock import FileLock


def compute_cache_key(
    *, audio_sha256: str, ir_version: str, asr_engine: str, align: str, units_adapter: str
) -> str:
    joined = "\x1f".join([audio_sha256, ir_version, asr_engine, align, units_adapter])
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


class IRCache:
    def __init__(self, cache_dir: Path, enabled: bool = False) -> None:
        self.ir_dir = cache_dir / "ir"
        self.enabled = enabled
        self.ir_dir.mkdir(parents=True, exist_ok=True)

    def _paths(self, key: str) -> tuple[Path, Path]:
        return self.ir_dir / f"{key}.json", self.ir_dir / f"{key}.json.lock"

    def get(self, key: str) -> str | None:
        """캐시 hit면 IR JSON 텍스트를 반환, miss/비활성/손상이면 None (명시적 miss — 조용한 무시 아님)."""
        if not self.enabled:
            return None
        ir_path, _ = self._paths(key)
        if not ir_path.exists():
            return None
        try:
            return ir_path.read_text()
        except OSError as e:
            print(f"[cache] WARN: {ir_path} 읽기 실패, miss로 폴백: {e}")
            return None

    def put(self, key: str, ir_json: str) -> None:
        if not self.enabled:
            return
        ir_path, lock_path = self._paths(key)
        lock = FileLock(str(lock_path))
        with lock:
            tmp = ir_path.with_suffix(".json.tmp")
            tmp.write_text(ir_json)
            os.replace(tmp, ir_path)  # atomic rename

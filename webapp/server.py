#!/usr/bin/env python
"""사용자 관점 로컬 웹 UI — 녹음 저장/평가를 버튼 두 개로 분리 (design vs 사용 관점 분리).

CLI(`scripts/practice.py`)는 개발자/실험용으로 그대로 둔다. 이 서버는 매일 쓰는
연습 루프의 "사용" 쪽만 담당하고, 내부적으로는 완전히 같은 src/ 파이프라인
(generate_ir → 추출기 → score_response → html_report)을 재사용한다.

실행:
    python webapp/server.py
    브라우저에서 http://localhost:5000 접속

WhisperX/LLM 백엔드는 서버 시작 시 한 번만 로드한다 — 요청마다 로드하면 너무 느리다.
녹음은 브라우저 MediaRecorder가 webm으로 주므로 ffmpeg로 wav 변환 후 우리 파이프라인에
넣는다(soundfile은 webm/opus를 못 읽음).
"""
from __future__ import annotations

import json
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from flask import Flask, jsonify, request, send_file, send_from_directory  # noqa: E402
import yaml  # noqa: E402

from src.align.whisperx_align import WhisperXBackend  # noqa: E402
from src.ir import audio_quality  # noqa: E402
from src.ir.audio_io import load_and_clean  # noqa: E402
from src.ir.fillers import load_filler_set  # noqa: E402
from src.ir.generator import GeneratorPaths, generate_ir  # noqa: E402
from src.ir.schema import PromptBlock  # noqa: E402
from src.ir.speaker_profile import compute_self_session_speaker_ref  # noqa: E402
from src.llm.factory import load_llm_backend  # noqa: E402
from src.report.html_report import write_html_report  # noqa: E402
from src.scoring.calibrate import load_calibrator  # noqa: E402
from src.scoring.pipeline import score_response  # noqa: E402

RECORDINGS_DIR = REPO_ROOT / "data" / "recordings"
REPORTS_DIR = REPO_ROOT / "data" / "reports"
INDEX_PATH = RECORDINGS_DIR / "index.json"
PROMPT_SET = REPO_ROOT / "configs" / "prompts" / "opic_ih_v0.yaml"

app = Flask(__name__)

# --- 전역 상태: 서버 시작 시 1회 로드 ---
_asr_backend: WhisperXBackend | None = None
_llm_backend = None
_filler_set: set[str] | None = None
_calibrator = None


def _ensure_backends_loaded() -> None:
    global _asr_backend, _llm_backend, _filler_set, _calibrator
    if _asr_backend is not None:
        return
    print("WhisperX 모델 로드 중 (large-v3)... (서버 시작 시 1회)", flush=True)
    _asr_backend = WhisperXBackend(model_size="large-v3", device="cuda", compute_type="float16")
    _filler_set = load_filler_set(REPO_ROOT / "configs" / "fillers.en.yaml")
    _calibrator = load_calibrator()
    try:
        _llm_backend = load_llm_backend()
        print(f"LLM 백엔드 로드됨: {_llm_backend.name}", flush=True)
    except RuntimeError as e:
        print(f"(content judge 비활성 — {e})", flush=True)
        _llm_backend = None
    print("준비 완료.", flush=True)


# --- 녹음 인덱스 (JSON 파일, DB 없이 단순하게) ---

def _load_index() -> list[dict]:
    if not INDEX_PATH.exists():
        return []
    return json.loads(INDEX_PATH.read_text())


def _save_index(records: list[dict]) -> None:
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(json.dumps(records, indent=2, ensure_ascii=False))


def _load_prompts() -> list[dict]:
    data = yaml.safe_load(PROMPT_SET.read_text())
    return data["prompts"]


# --- 라우트 ---

@app.route("/")
def index():
    return send_from_directory(Path(__file__).parent / "templates", "index.html")


@app.route("/api/prompts")
def api_prompts():
    return jsonify(_load_prompts())


@app.route("/api/recordings", methods=["GET"])
def api_list_recordings():
    return jsonify(_load_index())


@app.route("/api/recordings", methods=["POST"])
def api_save_recording():
    prompt_id = request.form.get("prompt_id")
    audio_file = request.files.get("audio")
    if not prompt_id or not audio_file:
        return jsonify({"error": "prompt_id와 audio가 필요함"}), 400

    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    rec_id = uuid.uuid4().hex[:12]
    webm_path = RECORDINGS_DIR / f"{rec_id}.webm"
    wav_path = RECORDINGS_DIR / f"{rec_id}.wav"
    audio_file.save(webm_path)

    result = subprocess.run(
        ["ffmpeg", "-y", "-i", str(webm_path), "-ar", "48000", "-ac", "1", str(wav_path)],
        capture_output=True, text=True,
    )
    webm_path.unlink(missing_ok=True)
    if result.returncode != 0 or not wav_path.exists():
        return jsonify({"error": f"ffmpeg 변환 실패: {result.stderr[-500:]}"}), 500

    record = {
        "id": rec_id,
        "prompt_id": prompt_id,
        "created_at": datetime.now(timezone.utc).astimezone().isoformat(),
        "wav_path": str(wav_path),
        "evaluated": False,
        "result": None,
    }
    records = _load_index()
    records.append(record)
    _save_index(records)
    return jsonify(record)


@app.route("/api/recordings/<rec_id>", methods=["DELETE"])
def api_delete_recording(rec_id: str):
    records = _load_index()
    target = next((r for r in records if r["id"] == rec_id), None)
    if target is None:
        return jsonify({"error": "not found"}), 404
    Path(target["wav_path"]).unlink(missing_ok=True)
    report_path = REPORTS_DIR / f"{rec_id}.html"
    report_path.unlink(missing_ok=True)
    records = [r for r in records if r["id"] != rec_id]
    _save_index(records)
    return jsonify({"ok": True})


@app.route("/api/recordings/<rec_id>/evaluate", methods=["POST"])
def api_evaluate(rec_id: str):
    _ensure_backends_loaded()

    records = _load_index()
    target = next((r for r in records if r["id"] == rec_id), None)
    if target is None:
        return jsonify({"error": "not found"}), 404

    prompts = {p["id"]: p for p in _load_prompts()}
    p = prompts.get(target["prompt_id"])
    if p is None:
        return jsonify({"error": f"prompt_id {target['prompt_id']!r}를 못 찾음"}), 400
    prompt = PromptBlock(id=p["id"], text=p["text"], task_type=p["task_type"], target_level=p["target_level"])

    wav_path = Path(target["wav_path"])
    cleaned = load_and_clean(wav_path)
    noise_floor = audio_quality.estimate_noise_floor_from_response(cleaned.native, cleaned.native_sr)
    speaker_ref = compute_self_session_speaker_ref([wav_path])

    paths = GeneratorPaths(
        audio_store=REPO_ROOT / "data" / "audio",
        frames_store=REPO_ROOT / "data" / "frames",
        cache=REPO_ROOT / "data" / "ir_cache",
    )
    ir = generate_ir(
        raw_audio_path=wav_path,
        response_id=f"webapp_{rec_id}",
        prompt=prompt,
        speaker_ref=speaker_ref,
        backend=_asr_backend,
        filler_set=_filler_set,
        noise_floor_rms=noise_floor,
        paths=paths,
    )
    report = score_response(ir, llm_backend=_llm_backend, calibrator=_calibrator)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    write_html_report(report, REPORTS_DIR / f"{rec_id}.html")

    target["evaluated"] = True
    target["result"] = {
        "gate": report["gate"],
        "overall": report["overall"],
        "dims": report.get("dims_calibrated"),
    }
    _save_index(records)
    return jsonify(target)


@app.route("/reports/<rec_id>")
def view_report(rec_id: str):
    path = REPORTS_DIR / f"{rec_id}.html"
    if not path.exists():
        return "리포트 없음 — 먼저 평가하세요", 404
    return send_file(path)


if __name__ == "__main__":
    print("http://localhost:5000 에서 접속하세요. (평가 버튼 누르면 그때 모델 로드 시작)", flush=True)
    app.run(host="0.0.0.0", port=5000, debug=False)

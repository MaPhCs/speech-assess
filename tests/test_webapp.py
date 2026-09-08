"""webapp/server.py 테스트. ASR/LLM 로딩이 필요한 /evaluate는 제외(무겁다 — 라이브 확인은
2026-09-08에 curl로 완료, CLAUDE.md §10 참고). 나머지 라우트는 Flask test_client로 검증하며,
실제 data/ 디렉토리를 안 건드리도록 경로를 tmp_path로 갈아끼운다."""
import io
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "webapp"))

import server  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "RECORDINGS_DIR", tmp_path / "recordings")
    monkeypatch.setattr(server, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(server, "INDEX_PATH", tmp_path / "recordings" / "index.json")
    server.app.config["TESTING"] = True
    with server.app.test_client() as c:
        yield c


def _sine_wav_bytes() -> bytes:
    import numpy as np
    import soundfile as sf

    buf = io.BytesIO()
    t = np.linspace(0, 1, 16000)
    sf.write(buf, 0.1 * np.sin(2 * 3.14159 * 220 * t), 16000, format="WAV")
    buf.seek(0)
    return buf.read()


def test_index_page(client):
    res = client.get("/")
    assert res.status_code == 200
    assert b"speech-assess" in res.data


def test_api_prompts_returns_20_items(client):
    res = client.get("/api/prompts")
    assert res.status_code == 200
    prompts = res.get_json()
    assert len(prompts) == 20
    assert {"id", "text", "task_type", "target_level"} <= prompts[0].keys()


def test_save_recording_creates_wav_and_index_entry(client):
    data = {
        "prompt_id": "p_narr_04",
        "audio": (io.BytesIO(_sine_wav_bytes()), "test.wav"),
    }
    res = client.post("/api/recordings", data=data, content_type="multipart/form-data")
    assert res.status_code == 200
    record = res.get_json()
    assert record["prompt_id"] == "p_narr_04"
    assert record["evaluated"] is False
    assert Path(record["wav_path"]).exists()

    listed = client.get("/api/recordings").get_json()
    assert len(listed) == 1
    assert listed[0]["id"] == record["id"]


def test_save_recording_missing_fields_returns_400(client):
    res = client.post("/api/recordings", data={}, content_type="multipart/form-data")
    assert res.status_code == 400


def test_delete_recording_removes_wav_and_index_entry(client):
    data = {"prompt_id": "p_narr_04", "audio": (io.BytesIO(_sine_wav_bytes()), "test.wav")}
    record = client.post("/api/recordings", data=data, content_type="multipart/form-data").get_json()
    wav_path = Path(record["wav_path"])
    assert wav_path.exists()

    res = client.delete(f"/api/recordings/{record['id']}")
    assert res.status_code == 200
    assert not wav_path.exists()
    assert client.get("/api/recordings").get_json() == []


def test_delete_nonexistent_recording_returns_404(client):
    res = client.delete("/api/recordings/doesnotexist")
    assert res.status_code == 404


def test_evaluate_nonexistent_recording_returns_404(client, monkeypatch):
    # _ensure_backends_loaded()가 실제로 WhisperX를 당기지 않도록 no-op으로 바꿔둔다
    monkeypatch.setattr(server, "_ensure_backends_loaded", lambda: None)
    res = client.post("/api/recordings/doesnotexist/evaluate")
    assert res.status_code == 404


def test_view_nonexistent_report_returns_404(client):
    res = client.get("/reports/doesnotexist")
    assert res.status_code == 404

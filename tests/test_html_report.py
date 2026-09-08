from pathlib import Path

from src.report.html_report import render_html, write_html_report

PASS_REPORT = {
    "response_id": "r_test",
    "gate": "PASS",
    "gate_reasons": [],
    "raw_features": {"fluency.mlr_sec": 1.234, "discourse.tense_coverage": 0.333},
    "dims": {"discourse_range": 0.4, "fluency": 0.6},
    "dims_calibrated": {"discourse_range": 0.45, "fluency": 0.62},
    "missing_dims": ["content"],
    "overall": 0.53,
    "provenance": {"calibrator": "identity", "judge_backend": None, "rubric_id": "opic_ih_v1"},
}

FAIL_REPORT = {
    "response_id": "r_bad",
    "gate": "FAIL",
    "gate_reasons": ["n_tokens=5 < min 30"],
    "raw_features": {},
    "dims": None,
    "dims_calibrated": {},
    "missing_dims": [],
    "overall": None,
    "provenance": {},
}


def test_render_html_pass_contains_key_values():
    out = render_html(PASS_REPORT)
    assert "r_test" in out
    assert "PASS" in out
    assert "0.53" in out  # overall
    assert "0.45" in out  # calibrated discourse_range
    assert "내용" in out  # missing_dims 표기 (content -> 한글 라벨로 렌더됨)
    assert "identity" in out  # provenance


def test_render_html_fail_shows_reasons_no_dims_table():
    out = render_html(FAIL_REPORT)
    assert "FAIL" in out
    assert "n_tokens=5" in out
    assert "종합" not in out  # FAIL이면 차원/종합 섹션 자체가 없어야 함


def test_render_html_escapes_html_in_response_id():
    report = {**PASS_REPORT, "response_id": "<script>alert(1)</script>"}
    out = render_html(report)
    assert "<script>alert(1)</script>" not in out
    assert "&lt;script&gt;" in out


def test_write_html_report_creates_file(tmp_path: Path):
    out_path = tmp_path / "sub" / "report.html"
    write_html_report(PASS_REPORT, out_path)
    assert out_path.exists()
    assert "r_test" in out_path.read_text(encoding="utf-8")

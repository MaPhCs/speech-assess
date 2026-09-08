"""리포트 UI (M8) — score_response()의 결과 dict를 사람이 보기 좋은 단일 HTML 파일로.

외부 CDN 없이 인라인 CSS만 쓴다 — 로컬에서 브라우저로 그냥 열어보는 용도라
네트워크 연결이 필요 없어야 한다.
"""
from __future__ import annotations

import html
from pathlib import Path

_DIM_LABELS = {
    "discourse_range": "담화 범위 (Discourse)",
    "fluency": "유창성 (Fluency)",
    "content": "내용 (Content)",
}


def _bar(score: float) -> str:
    pct = max(0, min(100, round(score * 100)))
    return (
        f'<div class="bar"><div class="bar-fill" style="width:{pct}%"></div>'
        f'<span class="bar-label">{score:.2f}</span></div>'
    )


def render_html(report: dict) -> str:
    gate = report["gate"]
    gate_class = {"PASS": "pass", "DEGRADED": "degraded", "FAIL": "fail"}[gate]

    if gate == "FAIL":
        reasons = "".join(f"<li>{html.escape(r)}</li>" for r in report["gate_reasons"])
        body = f"""
        <div class="gate {gate_class}">게이트: FAIL — 점수 없음</div>
        <ul class="reasons">{reasons}</ul>
        """
    else:
        degraded_note = ""
        if gate == "DEGRADED":
            reasons = "".join(f"<li>{html.escape(r)}</li>" for r in report["gate_reasons"])
            degraded_note = f'<ul class="reasons">{reasons}</ul>'

        dims_rows = "".join(
            f'<tr><td>{_DIM_LABELS.get(d, d)}</td><td>{_bar(score)}</td></tr>'
            for d, score in report["dims_calibrated"].items()
        )
        missing_note = ""
        if report["missing_dims"]:
            missing = ", ".join(_DIM_LABELS.get(d, d) for d in report["missing_dims"])
            missing_note = f'<p class="missing">생략된 차원: {html.escape(missing)}</p>'

        features_rows = "".join(
            f"<tr><td>{html.escape(k)}</td><td>{v:.3f}</td></tr>"
            for k, v in sorted(report["raw_features"].items())
        )

        overall = report["overall"]
        prov = report["provenance"]

        body = f"""
        <div class="gate {gate_class}">게이트: {gate}</div>
        {degraded_note}

        <h2>차원 점수</h2>
        <table class="dims">{dims_rows}</table>
        {missing_note}

        <h2>종합</h2>
        <div class="overall">{overall:.3f}</div>
        <p class="provenance">보정: {html.escape(prov['calibrator'])}
            &nbsp;|&nbsp; judge_backend: {html.escape(str(prov['judge_backend']))}
            &nbsp;|&nbsp; rubric: {html.escape(prov['rubric_id'])}</p>

        <details>
          <summary>원시 지표 (raw_features)</summary>
          <table class="features">{features_rows}</table>
        </details>
        """

    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>{html.escape(report['response_id'])} — 채점 리포트</title>
<style>
  body {{ font-family: -apple-system, "Segoe UI", sans-serif; max-width: 640px;
         margin: 2rem auto; padding: 0 1rem; color: #222; background: #fafafa; }}
  h1 {{ font-size: 1.3rem; }}
  h2 {{ font-size: 1rem; color: #555; margin-top: 1.5rem; }}
  .gate {{ display: inline-block; padding: 0.3rem 0.8rem; border-radius: 4px;
           font-weight: bold; color: white; }}
  .gate.pass {{ background: #2e7d32; }}
  .gate.degraded {{ background: #ef6c00; }}
  .gate.fail {{ background: #c62828; }}
  .reasons {{ color: #c62828; font-size: 0.9rem; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 0.5rem; }}
  td {{ padding: 0.35rem 0.5rem; border-bottom: 1px solid #e0e0e0; }}
  .dims td:first-child {{ width: 40%; }}
  .bar {{ position: relative; background: #e0e0e0; border-radius: 3px; height: 1.3rem; }}
  .bar-fill {{ background: #1976d2; height: 100%; border-radius: 3px; }}
  .bar-label {{ position: absolute; left: 0.5rem; top: 0; font-size: 0.8rem; line-height: 1.3rem; }}
  .overall {{ font-size: 2rem; font-weight: bold; color: #1976d2; }}
  .provenance {{ font-size: 0.8rem; color: #777; }}
  .missing {{ font-size: 0.85rem; color: #ef6c00; }}
  .features td:last-child {{ text-align: right; font-variant-numeric: tabular-nums; }}
  summary {{ cursor: pointer; color: #555; margin-top: 1rem; }}
</style>
</head>
<body>
<h1>{html.escape(report['response_id'])}</h1>
{body}
</body>
</html>
"""


def write_html_report(report: dict, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render_html(report), encoding="utf-8")

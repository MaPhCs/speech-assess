# 전체 파이프라인 구조 (구현 기준, M0~M8)

> 이 문서는 "왜 이렇게 설계했나"를 다루지 않는다 — 그건 `CLAUDE.md`(SSOT)와
> `docs/IR-spec-v1.0.md`의 몫이다. 여기서는 **지금 코드가 실제로 어디에 뭘로
> 구현돼 있고 어떻게 연결되는지**만 다룬다. 결정의 근거가 궁금하면 CLAUDE.md §10
> 결정 로그를 봐라 — 여기엔 안 옮겨 적는다(중복 방지).
>
> 최종 갱신: M8 완료 시점(2026-09-08, CLAUDE.md §7의 M0~M8 전 마일스톤 완료).
> 새 작업이 구조를 바꾸면 이 문서도 갱신할 것.

---

## 1. 한눈에 보기

```mermaid
flowchart TD
    A[원본 wav] --> B["src/ir/generator.py<br/>generate_ir()"]
    B --> C["IR (frozen, pydantic)<br/>src/ir/schema.py"]

    C --> D1["FluencyTemporalExtractor<br/>src/extractors/fluency.py"]
    C --> D2["DiscourseExtractor<br/>src/extractors/discourse.py"]
    C --> D3["ContentJudgeExtractor<br/>src/extractors/content.py"]
    C --> D4["ProsodyExtractor<br/>src/extractors/prosody.py"]
    D3 -.uses.-> L["LLMBackend<br/>src/llm/"]
    D4 -.reads npz.-> F["ir.frames 사이드카"]

    D1 --> E["features: dict[str,float]"]
    D2 --> E
    D3 --> E
    D4 --> E

    C --> G["① gate.evaluate()<br/>src/scoring/gate.py"]
    G -- FAIL --> R0["리포트: 점수 없음"]
    G -- PASS/DEGRADED --> S["② subscore.normalize()<br/>③ dimension_score()<br/>src/scoring/pipeline.py"]
    E --> S
    S --> Cal["④ Calibrator.apply()<br/>src/scoring/calibrate.py<br/>(지금은 Identity)"]
    Cal --> R["⑤ report dict<br/>(dims, overall, provenance)"]

    CLI["scripts/practice.py"] -.orchestrates A→R.-> A
```

핵심 불변식(IR-spec §5): **생산자(정렬 계층)와 소비자(추출기)는 IR을 통해서만 통신한다.**
추출기는 원본 오디오나 WhisperX/spaCy를 직접 건드리지 않는다 — 전부 `generator.py`가
끝낸 뒤의 frozen IR만 본다. 예외는 `requires: {"audio"}`를 선언하는 오디오 추출기뿐인데,
지금까지(M2/M4/M5/M7) 만든 추출기 넷은 전부 IR-only다 — M7의 prosody 추출기도 원본
오디오가 아니라 `ir.frames`(이미 IR의 일부인 npz 사이드카)만 읽는다.

---

## 2. IR 계층 — `src/ir/`, `src/align/`, `src/adapters/units/`

**생성 순서** (IR-spec §6 그대로, `generator.generate_ir()`가 오케스트레이션):

```
raw wav
  → audio_io.load_and_clean()       DC 오프셋 제거 + 16kHz(ASR용)/원본 샘플레이트(F0용) 두 갈래
  → align.whisperx_align.WhisperXBackend.transcribe_and_align()   ASR + wav2vec2 정렬
  → (pauses 계산: 토큰 간 gap >= configs/pipeline.yaml의 pauses.boundary_threshold_sec)
  → frames.extract_and_save()       Parselmouth F0/intensity → npz 사이드카
  → adapters.units.as_unit_en_v0.segment()   AS-unit 분할 (spaCy)
  → assign_pause_loc()              쉼을 inter_clause/intra_clause로 분류
  → audio_quality.estimate()        SNR/발화비율/클리핑
  → IR.freeze(draft)                pydantic 검증 + 동결
```

| 파일 | 역할 |
|---|---|
| `src/ir/schema.py` | `IRDraft`(mutable) / `IR`(frozen, `IR.freeze()`가 유일한 생성 경로). 서브모델 전부 개별 frozen + tuple 필드로 R1 강제 |
| `src/ir/generator.py` | 위 생성 순서 전체를 오케스트레이션하는 `generate_ir()`. 캐시 조회/저장도 여기서 |
| `src/ir/audio_io.py` | `load_and_clean()` — DC 제거, 16kHz 리샘플. `sha256_file()`도 여기 |
| `src/ir/frames.py` | `extract_and_save()` — Parselmouth로 f0_hz/voiced/intensity_db npz 저장, 길이 불일치 시 truncate+경고 |
| `src/ir/audio_quality.py` | `estimate()`(SNR/발화비율/클리핑), `noise_floor_rms()`(roomtone 기반), `estimate_noise_floor_from_response()`(roomtone 없을 때 폴백, M5에서 추가) |
| `src/ir/cache.py` | `IRCache`, `compute_cache_key()` — `sha256(audio)+ir_version+asr.engine+align+units_adapter`. 기본 off |
| `src/ir/fillers.py` | `load_filler_set()`, `is_filler()` — `configs/fillers.en.yaml` 로더 |
| `src/ir/speaker_profile.py` | `compute_self_session_speaker_ref()` — 세션(또는 응답 1건)의 F0로 speaker_ref 계산 |
| `src/align/whisperx_align.py` | `WhisperXBackend` — large-v3 로드/transcribe/align 래퍼. `vad_method="silero"` 고정(pyannote는 HF 토큰 필요해서 안 씀) |
| `src/adapters/units/as_unit_en_v0.py` | `segment()`, `assign_pause_loc()` — 쉼 경계 + spaCy finite clause/tense 판정. **M1의 `_prelim` 잠정본은 M4에서 삭제됨** |

`response_id`별로 만들어지는 파일: `data/audio/<id>.wav`(DC 제거된 안정 사본),
`data/frames/<id>.npz` 또는 fixture용 `tests/fixtures/sidecar/<id>.npz`.

---

## 3. 추출기 계층 — `src/extractors/`

`src/extractors/base.py`가 계약을 정의한다:

```python
class Extractor(Protocol):
    name: str
    requires: set[str]
    lang_scope: str
    def extract(self, ir: IR) -> dict[str, float]: ...
```

| 구현체 | `name` | `requires` | 반환 필드 | 비고 |
|---|---|---|---|---|
| `fluency.FluencyTemporalExtractor` | `fluency.temporal` | `{"tokens","pauses"}` | `fluency.mlr_sec`, `filler_per_min`, `pause_rate`, `articulation_rate` | `ir.units` 안 씀(§ 아래 참고) |
| `discourse.DiscourseExtractor` | `discourse.as_unit` | `{"units"}` | `discourse.clauses_per_unit`, `tense_coverage` | `ir.units_adapter != "as_unit_en_v0"`면 명시적 실패 |
| `content.ContentJudgeExtractor` | `content.judge` | `{"prompt","tokens"}` | `content.task_completion`, `elaboration`, `coherence` | 유일하게 `__init__(backend)`가 필요 — LLM 호출이라 |
| `prosody.ProsodyExtractor` | `prosody.f0_intensity` | `{"frames","units","speaker_ref"}` | `prosody.f0_range_st`, `falling_terminal_ratio`, `intensity_variability` | **`ir.frames` npz를 실제로 여는 유일한 추출기**(나머지는 토큰/유닛만 씀). F0는 화자 median 기준 반음으로 정규화 |

**의도적 설계**: fluency 추출기는 `ir.units`를 전혀 참조하지 않는다 — `ir.pauses`만으로
직접 run을 구성한다. units_adapter가 M1→M4로 바뀌어도(그리고 앞으로 또 바뀌어도) fluency
추출기는 영향받지 않는다.

**`ProsodyExtractor`는 아직 채점 체인에 안 물려 있다**: `configs/rubrics/opic_ih_v1.yaml`에
prosody 차원 자체가 없다(discourse_range/fluency/content 셋만 가중치 1.0을 채움) —
CLAUDE.md §7의 M7 범위가 "추출기 구현"까지지 "루브릭에 반영"은 아니라서다. `practice.py`
리포트에는 지금 prosody 지표가 안 나온다 — 넣으려면 rubric yaml에 차원을 추가하고
`score_response()`에 추출기 호출을 더해야 한다.

**`ContentJudgeExtractor`만 다른 패턴**: `requires`에 `"prompt"`가 들어가고(문항 텍스트가
필요), 생성자가 `LLMBackend`를 받는다. `backend.name`이 `"local."`로 시작하면
`self_consistency_median()`(3회→중앙값)을 자동 적용하고, `"api."`는 1회만 호출한다
(`src/llm/backend.py`). **judge_backend 문자열은 이 dict에 안 들어간다** — Protocol의
"평평한 float만" 규칙 때문에, provenance는 `src/scoring/pipeline.py`가 별도로 붙인다.

---

## 4. LLM 백엔드 계층 — `src/llm/`

```python
class LLMBackend(Protocol):
    name: str
    def complete(self, system, user, schema=None, temperature=0.0) -> str: ...
```

| 파일 | 클래스 | 비고 |
|---|---|---|
| `backend.py` | — | `parse_json_response()`(스키마 검증+명시적 실패), `self_consistency_median()`, `attach_provenance()` |
| `api_anthropic.py` | `AnthropicBackend` (`name="api.anthropic"`) | `.env`의 `ANTHROPIC_API_KEY` 사용. **temperature 파라미터는 무시**(Sonnet 5 세대는 지원 안 함, 400 남). JSON 강제는 `output_config.format`(json_schema)로 — 프롬프트 지시가 아니라 서버가 보장 |
| `local_exaone.py` | `ExaoneLocalBackend` (`name="local.exaone-3.5-7.8b-q4"`) | HF `LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct`, `revision="496aef0"`로 고정(리포 최신 커밋이 transformers v5 API를 요구해서 우리 4.57.6과 안 맞음 — 그 이전 커밋에 고정). bitsandbytes 4bit, `device_map="auto"`. 지연 로드(`_ensure_loaded()`는 첫 `complete()` 호출 때만) |
| `factory.py` | `load_llm_backend(config=None)` | `configs/pipeline.yaml`의 `llm.backend`(`api`\|`local`)로 위 둘 중 하나를 만든다. 이게 "API/로컬 교체형"의 실제 스위치 |

시도했다가 접은 local 백엔드 경로(ollama — sudo/서비스, llama-cpp-python — AVX512 전용
wheel이라 이 CPU에서 SIGILL)는 CLAUDE.md §10(2026-09-07)에 기록. 코드에는 안 남아있음.

---

## 5. 채점 체인 — `src/scoring/`

CLAUDE.md §4.5의 5단계가 그대로 함수/클래스로 나뉜다:

| 단계 | 파일:함수 | 설명 |
|---|---|---|
| ① 유효성 게이트 | `gate.py:evaluate(ir, validity)` | `GateResult(status, reasons)`. FAIL = `validity`의 `min_duration_sec`/`min_tokens`/`min_asr_conf` 미달. DEGRADED = `snr_db<15` 또는 `clipping_ratio>0`(FAIL 아닐 때만) |
| ② 소점수 | `subscore.py:normalize(value, lo, hi, dir)` | `clamp((x-lo)/(hi-lo),0,1)`, `dir="down"`이면 `1-x` |
| ③ 차원 점수 | `pipeline.py:_dimension_score(dim_cfg, features)` | `features:` 있으면 소점수 평균, `judge:` 있으면 해당 criteria들의 평균 |
| ④ 보정 | `calibrate.py:IdentityCalibrator` / `RidgeCalibrator` | Identity는 그대로 반환. `RidgeCalibrator`(M8)는 차원별 독립 1피처 ridge(`configs/calibration/ridge_opic_ih_v1.json`에서 slope/intercept 로드) — 계수 없는 차원(content)은 identity 폴백. `calibrate.py:load_calibrator()`가 계수 파일 있으면 ridge, 없으면 identity를 고른다 |
| ⑤ 리포트 | `pipeline.py:score_response()` | 전부 오케스트레이션. 반환 dict 구조는 아래 |

`score_response(ir, rubric=None, llm_backend=None, calibrator=None) -> dict`가 진입점.
`rubric`을 안 주면 `load_rubric()`이 `configs/rubrics/opic_ih_v1.yaml`을 읽는다.
`calibrator`를 안 주면 `IdentityCalibrator()`가 기본값 — `practice.py`는 명시적으로
`load_calibrator()`를 넘겨서 ridge가 있으면 그걸 쓴다.
`llm_backend`가 `None`이면 **content 차원은 계산을 건너뛰고** `missing_dims`에 기록하며,
`overall`은 남은 차원 가중치로 재정규화된다(조용히 0점 처리 안 함).

**RidgeCalibrator 계수는 `scripts/train_ridge_calibrator.py`가 오프라인으로 학습**한다
(`scripts/si_anchor_table.py --save_cache`가 만든 제출자별 feature+마크 캐시 입력) —
런타임(`RidgeCalibrator` 클래스 자체)은 sklearn을 안 쓰고 JSON만 읽는다. 한계는
`RidgeCalibrator` docstring 참고(S&I dev-P1 표본에 없는 낮은 점수대 화자에겐 외삽).

반환 dict의 모양:
```python
{
    "response_id": str,
    "gate": "PASS" | "DEGRADED" | "FAIL",
    "gate_reasons": list[str],
    "raw_features": dict[str, float],       # FAIL이면 없음
    "dims": dict[str, float],                # 차원별 원점수
    "dims_calibrated": dict[str, float],     # calibrator.apply() 결과
    "missing_dims": list[str],               # backend 없어서 건너뛴 차원
    "overall": float | None,
    "provenance": {"calibrator": str, "judge_backend": str | None, "rubric_id": str},
}
```

**리포트 UI (M8)**: `src/report/html_report.py:render_html(report)`가 이 dict를 받아
외부 CDN 없는 단일 정적 HTML 문자열을 만든다(`write_html_report()`는 파일로 저장).
CLAUDE.md §5가 처음부터 비워뒀던 `src/report/` 자리를 이걸로 채움. `practice.py
--html_report <경로>`가 호출부.

---

## 6. 설정 파일 지도 — `configs/`

| 파일 | 읽는 코드 | 내용 |
|---|---|---|
| `pipeline.yaml` | `src/config.py:load_pipeline_config()` (lru_cache) | 쉼 임계값(`pauses.boundary_threshold_sec`), `llm.backend` 기본값 |
| `fillers.en.yaml` | `src/ir/fillers.py` | 필러 단어 목록 (언어별, 소유는 정렬 계층) |
| `prompts/baseline_v0.yaml` | `scripts/build_fixtures.py` | 베이스라인 10문항 (동결된 "before" 자산) |
| `prompts/opic_ih_v0.yaml` | `scripts/practice.py` | 연습 루프용 20문항 (baseline 10 + 신규 10) |
| `rubrics/opic_ih_v1.yaml` | `src/scoring/pipeline.py:load_rubric()` | 차원별 가중치·features/judge·validity. **lo/hi는 M6에서 S&I dev-P1 30명 실측치로 교체됨**(추측치 아님 — 파일 상단 주석에 갱신 이력) |
| `rubrics/prompts/opic_content.md` | (사람이 읽는 참조용 — 실제 프롬프트 문자열은 `src/extractors/content.py`의 `ContentJudgeExtractor.SYSTEM`에 하드코딩돼 있음. 이 md와 내용이 어긋나면 md를 갱신할 것) |
| `calibration/ridge_opic_ih_v1.json` | `src/scoring/calibrate.py:RidgeCalibrator`/`load_calibrator()` | M8에서 `scripts/train_ridge_calibrator.py`가 생성. `{dim_id: {slope, intercept, raw_range}}` — 코드가 아니라 데이터라 커밋됨 |

---

## 7. 실행 진입점 — `scripts/`

| 스크립트 | 언제 쓰나 |
|---|---|
| `smoke_test.py` | M0 스모크 테스트. 샘플 wav 하나로 ASR+정렬+F0가 도는지만 확인. IR 생성기 없이 whisperx/parselmouth 직접 호출 |
| `build_fixtures.py` | `tests/fixtures/`의 IR JSON + npz 사이드카를 (재)생성. **units_adapter나 IR 스키마를 바꾸면 이걸 다시 돌려야 함** |
| `practice.py` | **M5/M8 CLI 연습 루프.** `--audio <wav> --prompt_id <id>` → IR 생성 → 전체 추출기 → 채점 체인(`load_calibrator()`로 ridge 자동 적용) → 텍스트 리포트. `--html_report <경로>`로 M8 HTML 리포트도 저장 |
| `train_ridge_calibrator.py` | M8. `si_anchor_table.py --save_cache` 결과로 차원별 ridge 계수 학습, `configs/calibration/ridge_opic_ih_v1.json` 저장. sklearn 필요(런타임 `RidgeCalibrator`는 불필요) |
| `check_baseline.py` | (M0 이전부터 존재) 베이스라인 녹음 세션 품질 검수. `src/ir/audio_quality.py`가 이 스크립트의 SNR 계산 방식을 그대로 재사용 |
| `spike_test_exaone_bnb.py` | 정식 코드 아님 — M3에서 EXAONE bnb 로딩이 RAM/VRAM 예산 안에 들어오는지 확인한 1회성 스크립트. `local_exaone.py`의 근거 자료로 남겨둠 |

---

## 8. 로컬 웹 UI — `webapp/` (M8 이후)

`scripts/practice.py`(CLI, 개발/실험용)와 완전히 분리된 **사용자 관점** 진입점.
둘 다 내부적으로 같은 `src/` 파이프라인(`generate_ir` → 추출기 → `score_response` →
`html_report`)을 그대로 재사용한다 — 파이프라인 로직이 두 곳에 안 흩어짐.

```
webapp/
├── server.py             Flask 앱. python webapp/server.py 로 실행, :5000
└── templates/index.html  단일 페이지(문항 선택/녹음/저장/평가/리포트 링크)
```

| 라우트 | 동작 |
|---|---|
| `GET /` | `templates/index.html` 서빙 |
| `GET /api/prompts` | `configs/prompts/opic_ih_v0.yaml` 20문항을 JSON으로 |
| `POST /api/recordings` | 브라우저 MediaRecorder가 보낸 webm을 ffmpeg로 wav 변환 후 `data/recordings/`에 저장, `index.json`(DB 없이 단순 JSON 목록)에 기록 |
| `POST /api/recordings/<id>/evaluate` | **평가 버튼.** `generate_ir` + `score_response`(`load_calibrator()`로 ridge 자동 적용) 실행, `data/reports/<id>.html` 저장 |
| `GET /reports/<id>` | 저장된 HTML 리포트 서빙 |
| `DELETE /api/recordings/<id>` | wav+리포트+인덱스 항목 삭제 |

**WhisperX/LLM 백엔드는 서버 시작이 아니라 첫 `/evaluate` 호출 시점에 지연 로드**한다
(`server.py:_ensure_backends_loaded()`) — 서버를 띄워만 두고 안 쓸 때 GPU 메모리를
안 잡아먹게. `.env`를 로드한 셸에서 서버를 띄워야 content judge(api.anthropic)가
활성화된다 — 안 그러면 discourse/fluency 두 차원만 나온다(조용히 무시되지 않고
서버 콘솔에 "content judge 비활성" 로그가 뜬다).

`tests/test_webapp.py`는 ASR/LLM 로딩이 필요 없는 라우트만 자동 테스트한다(저장/삭제/
404/prompts 목록) — `/evaluate` 자체의 무거운 로직은 2026-09-08에 curl로 라이브 확인
(CLAUDE.md §10), pytest에는 없다.

---

## 9. S&I 코퍼스 인제스트 — `src/corpus/`, M6 스크립트

`~/sandi_workspace/`(S&I Corpus 2025)는 **읽기 전용으로만 참조**한다 — SANDI의 conda
환경이나 `baseline-pipeline/` 코드는 전혀 쓰지 않는다(HANDOFF.md §3).

| 파일 | 역할 |
|---|---|
| `src/corpus/sandi.py` | `reference-materials/`의 flist(`fileID→경로`)/STM(`fileID 채널 화자 t0 t1 <태그> 텍스트`)/marks(`제출자ID→점수`) 파서. `submission_id_from_file_id()`가 `"...-P10005"→"...-P1"` 이전까지를 제출자 ID로 뽑음 |
| `scripts/units_f1_eval.py` | `as_unit_en_v0` 경계 vs `stms/dev-asr.stm`(시간 기반) F1. `--save_cache`/`--cache_file`로 ASR 재실행 없이 임계값 재실험 가능 |
| `scripts/si_anchor_table.py --save_cache` | M8에서 추가 — 제출자별 평균 feature+마크를 JSON으로 저장해 `train_ridge_calibrator.py`가 ASR 재실행 없이 재사용(§5 참고) |
| `scripts/units_f1_wordindex.py` | 같은 검증을 `annotations/dev-trans-ref.json`의 단어 단위 `speech-unit-statement` 태그로 재실행(시간 오차 배제). `units_f1_eval.py`가 만든 캐시를 그대로 읽는다 |
| `scripts/si_anchor_table.py` | `sla-marks/dev-sla-{part}.tsv` + 제출자별 파일 평균 지표로 상관계수·lo/hi 산출. **rubric yaml을 자동 갱신하지 않음** — 결과 보고 사람이 반영 여부 판단 |

**M6 결론(2026-09-08, CLAUDE.md §10)**: units F1은 목표(0.7) 미달성 — 최고 0.369(단어
인덱스 기준). 근본 원인은 임계값이 아니라 "쉼으로 먼저 자르고 그 안에서 절을 세는"
알고리즘 구조 자체(파일당 우리 유닛 7.06개 vs S&I 2.87개, 2.5배 과분절) — 실제 개선은
전체 발화를 통으로 파싱하는 v1 재설계가 필요하며 별도 과제로 미룸. `opic_ih_v1.yaml`의
lo/hi는 dev-sla-P1 30명 실측으로 갱신됨(placeholder보다 훨씬 낮고 좁은 범위).

---

## 10. 테스트 구조 — `tests/`

**"오디오 없이 테스트"(CLAUDE.md §5)가 실제로 성립하는 이유**: `tests/fixtures/ir/*.json`
(frozen IR)과 `tests/fixtures/sidecar/*.npz`(frames)를 git에 커밋해뒀다. 테스트는 원본
wav나 GPU 없이 이 두 개만 로드해서 돈다 — `pytest tests/`가 3초 안에 끝나는 이유.

| 파일 | 대상 |
|---|---|
| `test_ir_schema.py` | IR 불변성(R1), tuple 불변성, fixture 스키마 검증 |
| `test_as_unit_en.py` | `as_unit_en_v0` — 합성 문장으로 finite/tense/병합/고립예외 정확한 값 검증 |
| `test_fluency_extractor.py` / `test_discourse_extractor.py` / `test_content_extractor.py` | 각 추출기. 합성 데이터(정확한 값) + fixture 3건(정성적 범위 확인) 둘 다 |
| `test_llm_backend.py` | `FakeBackend`로 self-consistency/파싱/provenance 로직. 실제 API/모델 호출 없음 |
| `test_scoring_gate.py` / `test_scoring_subscore.py` / `test_scoring_pipeline.py` | 채점 체인. `FakeBackend`로 content까지 포함한 end-to-end 확인 |

**주의**: `tests/fixtures/sidecar/`라는 이름은 의도적이다 — `.gitignore`의 `frames/`
패턴이 슬래시 없이 전체 깊이에 매칭돼서, 이 디렉토리를 `frames/`라고 지으면 git이
조용히 무시한다(M1에서 발견).

**실제 GPU/API 호출 검증**은 pytest가 아니라 스크립트 실행 기록으로 남는다 —
`build_fixtures.py`(fixture 생성 시), `practice.py`(라이브 실행), `spike_test_exaone_bnb.py`
(EXAONE 로딩) 각각의 실행 결과가 CLAUDE.md §10 결정 로그에 날짜별로 적혀 있다.

---

## 11. 빠른 참조표 — "이거 바꾸려면 어디?"

| 바꾸고 싶은 것 | 위치 |
|---|---|
| 쉼 임계값(0.25s) | `configs/pipeline.yaml` → `pauses.boundary_threshold_sec` |
| LLM 백엔드 기본값(api/local) | `configs/pipeline.yaml` → `llm.backend` |
| 필러 단어 목록 | `configs/fillers.en.yaml` |
| 루브릭 가중치·lo/hi | `configs/rubrics/opic_ih_v1.yaml` (lo/hi는 M6 전까지 건드리지 말 것) |
| content judge 프롬프트 | `src/extractors/content.py`의 `SYSTEM` (그리고 `configs/rubrics/prompts/opic_content.md`도 같이 갱신) |
| 유효성 게이트 DEGRADED 기준 | `src/scoring/gate.py`의 `DEGRADED_SNR_DB` |
| 연습 문항 20개 | `configs/prompts/opic_ih_v0.yaml` |
| units 분할 규칙(spaCy) | `src/adapters/units/as_unit_en_v0.py` — **바꾸면 fixture 재생성 필요**(`build_fixtures.py`) |
| 새 추출기 추가 | `src/extractors/base.py`의 `Extractor` Protocol 구현 + `src/scoring/pipeline.py:score_response()`에 호출 추가 |
| 새 IR 필드 추가 | 하지 말 것 — CLAUDE.md §3의 2질문 심사부터(anti-goal §8-1) |

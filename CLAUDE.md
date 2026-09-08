# CLAUDE.md — 발화 평가 파이프라인 (speech-assess)

> 이 문서는 설계 대화 전체를 응축한 **단일 진실 공급원(SSOT)**이다.
> Claude Code는 구현 전 이 문서를 읽고, 여기 정의된 계약을 위반하는 코드를 작성하지 않는다.
> 충돌 발생 시: 이 문서 > 코드 주석 > 임기응변.

---

## 0. 프로젝트 한 줄 요약

발화 오디오를 받아 **억양·자신감·유창성·내용 적합성**을 평가하는 파이프라인.
3단계 목표(영어 일반 → 영어 면접 → 한국어 면접)에서 **모델·언어를 갈아끼워도
골격이 재사용되도록** 언어 중립 IR을 허리로 하는 모듈 구조를 채택한다.

## 1. 목표와 구인(construct) 분석 — 왜 이렇게 설계했는가

| 단계 | 대상 | 측정 구인 | 정답 라벨 | 비고 |
|---|---|---|---|---|
| 1차 | 영어 일반 (OPIc IL→IH) | L2 언어 능력 | **풍부** (S&I Corpus 2025) | 가장 두껍게 |
| 2차 | 영어 면접 | 능력+수행 | 거의 없음 | **얇게** — 구인 전환 리허설 |
| 3차 | 한국어 면접 (최종) | **수행만** (전달+내용) | 없음 → 자체 제작 | 화자는 L1 모국어 화자 |

핵심 판단 3개:
1. **IL→IH는 발음이 아니라 담화 문제** (문장→문단, 현재→3시제, 회피→복잡화 대처).
   따라서 1차 지표는 담화·유창성 중심. 발음 지표는 최소한만.
2. **3차의 사용자는 모국어 화자** → 발음/문법/GOP 지표는 변별력 0, 폐기 대상.
   새 지표 추가 시 항상 "모국어 화자에게도 변별력 있나?"를 심사.
3. 1차의 진짜 산출물은 영어 점수기가 아니라 **골격 + 캘리브레이션 방법론**
   (라벨이 존재하는 유일한 환경에서 "사람 평가와 상관 r=?"을 말하는 능력).

이월 자산: 파이프라인 골격·IR·유창성 모듈·내용 모듈 코드·보정 방법론 (100%).
교체 자산: 정렬 모델, units 어댑터, 운율 구현(en ToBI ↔ K-ToBI), 루브릭 yaml.
폐기 자산: 발음·문법 오류 지표(3차에서).

## 2. 아키텍처

```
과제 생성기 → [캡처] → 정렬 계층(WhisperX) → IR(v1.0, 불변)
  → 병렬 추출기 {유창성 | 운율 | 담화 | 내용(LLM)}
  → 채점 체인 [①유효성 게이트 → ②소점수 → ③차원 → ④보정 → ⑤리포트]
```

- 모래시계 구조: 생산자(정렬)와 소비자(추출기)는 **IR을 통해서만** 통신
- 루브릭은 코드가 아니라 데이터(YAML): opic_ih_v1 / intv_en_v1 / intv_ko_ncs_v1
- 보정(Calibrator)은 `provenance` 의무: 모든 점수는 보정 여부·근거를 표시

## 3. IR 명세 v1.0 (요약 — 전문은 IR-spec-v1.0.md)

분석 단위 = 응답 1건. 생성 후 **불변(R1)**. 스키마 변경 = 설계 실패 신호(R2).
IR 1건 + 오디오만으로 채점 전체 재현 가능(R3: 자기 완결성).

```json
{
  "ir_version": "1.0", "response_id": "r_0293", "lang": "en-US",
  "prompt":  {"id","text","task_type","target_level"},
  "audio":   {"path","sha256","duration_sec","sr","snr_db","clipping_ratio"},
  "asr":     {"engine","align","mean_conf"},
  "tokens":  [{"i","text","t0","t1","conf","is_filler"}],
  "pauses":  [{"t0","t1","dur","loc"}],
  "frames":  {"step":0.01,"store":"sidecar","path":"frames/r_0293.npz",
              "sha256","arrays":["f0_hz","voiced","intensity_db"]},
  "units_adapter": "as_unit_en_v0",
  "units":   [{"id","type","t0","t1","token_range","clauses","tense"}],
  "speaker_ref": {"f0_median_hz","f0_iqr_st","src"}
}
```

- **frames는 사이드카 npz** (확정). voiced 마스크 필수.
- **units는 언어 어댑터의 유일한 기입 지점**. 1차 = `as_unit_en` 규칙 기반 (§5.2).
- 필드 추가 심사 2질문: ①소비자 2+가 쓰나? ②각자 계산하면 어긋나나? 둘 다 No면 추출기 내부로.
- 넣지 않는 것: jitter/shimmer/HNR(운율 내부), 점수·등급(IR은 관측, 점수는 해석).
- 생성 순서: 캡처 → ASR+정렬 → frames(Parselmouth)→npz → units 어댑터
  → pauses.loc → speaker_ref → sha256 → freeze.
- 캐시 키: sha256(audio)+ir_version+asr.engine+align+units_adapter.
- speaker_ref 콜드스타트: 첫 세션은 self_session, 10세션 후 rolling_10_sessions.

## 4. 모듈 계약

### 4.1 Extractor

```python
class Extractor(Protocol):
    name: str            # "fluency.temporal"
    requires: set[str]   # {"tokens","pauses"}; 원파형 필요시 "audio" 명시
    lang_scope: str      # "*" | "en" | "ko"
    def extract(self, ir: IR) -> dict[str, float]: ...
```

- 반환은 네임스페이스 평평한 float만 (`fluency.mlr_sec`). 중첩 금지 — 보정기가 고정 길이 벡터를 요구.
- 의존성 미충족 → **명시적 실패**. 조용한 0 반환은 최우선 금지사항.
- IR-only 추출기(이식성 高, 오디오 없이 테스트 가능) 우선. audio 추출기는 최소.

### 4.2 units 어댑터 `as_unit_en` v0 (규칙 기반, 확정)

1. 후보 경계: 쉼 ≥ 0.5s; 등위 접속사(and/but/so/then/because) 직전 쉼 ≥ 0.25s.
2. spaCy(en_core_web_trf 권장) 의존 구문 분석으로 finite clause 계산
   (ROOT + finite advcl/ccomp/relcl/conj).
3. finite 동사 없는 조각은 직전 유닛에 병합. 예외: 양쪽 쉼 ≥ 0.5s 고립 조각은 독립 인정.
4. tense = spaCy morph Tense + will/be going to 규칙 → {past,present,future} 집합.
5. 필러 토큰은 절 계산·접속사 판정에서 제외.
- 검증: S&I 수동 전사 서브셋(~55h) 경계와 F1 측정. F1<0.7이면 임계값 그리드 탐색.
- 알려진 한계: 무쉼 연결절 과소분할 → 유닛 길이 지표 과대평가 가능성을 리포트에 감안.

### 4.3 LLM 백엔드 (신규 확정 — API/로컬 교체형)

```python
class LLMBackend(Protocol):
    name: str  # "api.anthropic" | "local.exaone-3.5-7.8b-q4"
    def complete(self, system: str, user: str,
                 schema: dict | None = None, temperature: float = 0.0) -> str: ...
```

```yaml
# configs/pipeline.yaml
llm:
  backend: api              # api | local — 기본은 api (판정 일관성 우선, IR-spec §9와 일치)
  api:
    provider: anthropic
  local:
    model: exaone-3.5-7.8b-instruct   # 폴백: exaone-3.5-2.4b
    quant: q4                          # 4bit ≈ 5GB VRAM
    runtime: ollama                    # 또는 transformers+bnb
    # 실험/오프라인 용도. VRAM·비용 트레이드오프 확인 후 기본값 전환 검토 가능
```

소비자: ①내용 judge(주 용도) ②units LLM 분할기(v1 옵션, 규칙 기반의 후속 대안) ③리포트 문장 생성(옵션).

**규칙 (전부 강제):**
- temperature=0, JSON 스키마 강제, 파싱 실패 → 명시적 오류(조용한 0 금지)
- 로컬 소형 모델일 때 self-consistency: 동일 입력 3회 채점 → 중앙값 채택
- 모든 judge 결과에 `judge_backend` 기록 → 리포트 provenance로 전파
- **보정은 backend별로 유효**: judge A로 학습한 앵커·회귀는 judge B로 이월 금지.
  백엔드 교체 시 calibrator를 identity로 강등하고 재보정.
- VRAM 예산: ASR large-v3 fp16(~5GB) + EXAONE 7.8B q4(~5-6GB) 동시 상주 가능(16GB).
  부족 시 2.4B 폴백 또는 단계 순차 실행.
- 라이선스: EXAONE은 상업적 사용 제한 라이선스. 개인·연구용은 가능. 상업화 시 재검토 필수.

### 4.4 루브릭 (YAML, 데이터)

```yaml
rubric_id: opic_ih_v1
lang: en
dimensions:
  - id: discourse_range
    weight: 0.35
    features:
      - {name: discourse.clauses_per_unit, dir: up, lo: 1.0, hi: 2.4}
      - {name: discourse.tense_coverage,   dir: up, lo: 0.33, hi: 1.0}
  - id: fluency
    weight: 0.30
    features:
      - {name: fluency.mlr_sec,        dir: up,   lo: 2.0, hi: 7.0}
      - {name: fluency.filler_per_min, dir: down, lo: 2.0, hi: 14.0}
  - id: content
    weight: 0.35
    judge: {prompt_ref: rubrics/prompts/opic_content.md,
            criteria: [task_completion, elaboration, coherence]}
validity: {min_duration_sec: 20, min_tokens: 30, min_asr_conf: 0.65}
```

- 특징 유형은 두 가지뿐: 앵커 수치형(결정론) + judge형(LLM).
- **현재 lo/hi 값은 추측이다.** S&I 점수대 분포의 백분위로 교체하는 것이 M6의 목적.
- 앵커는 회귀 보정의 자리를 잡아두는 placeholder.

### 4.5 채점 체인

```
① 유효성 게이트  ir → PASS | DEGRADED | FAIL   # FAIL이면 점수 없이 진단만
② 소점수        clamp((x-lo)/(hi-lo),0,1); dir=down이면 1-x
③ 차원 점수      소점수 가중 평균
④ 보정          Calibrator.apply(dims, ir)
⑤ 리포트        dims' + provenance(보정 여부, judge_backend, 모델 버전)
```

```python
class Calibrator(Protocol):
    def apply(self, dims: dict[str,float], ir: IR) -> dict[str,float]: ...
    def provenance(self) -> str   # "identity" | "ridge@si2025-dev,n=940,r=0.71"
```

기본값 Identity. 라벨 확보 전 회귀 구현 금지.

## 5. 저장소 구조

```
speech-assess/
├── CLAUDE.md                  # 본 문서
├── HANDOFF.md                 # 세션 간 인계 상태 보고 (계약 아님, 충돌 시 본 문서 우선)
├── docs/IR-spec-v1.0.md
│   └── architecture.md        # 구현 기준 전체 구조 참조 (왜가 아니라 어디에 뭐가 있는지)
├── .env                        # API 키 실값 (gitignore, 사용자가 채워 넣음)
├── .env.example                 # .env 템플릿 (git 추적)
├── configs/
│   ├── pipeline.yaml          # llm backend, 쉼 임계값 등
│   ├── fillers.en.yaml  fillers.ko.yaml
│   ├── prompts/baseline_v0.yaml  # 베이스라인 녹음 10문항 (M5 과제 생성기 전반부로 재사용)
│   └── rubrics/ opic_ih_v1.yaml  prompts/opic_content.md
├── src/
│   ├── align/                 # WhisperX 래퍼 → IR 생성기 (§3 생성 순서)
│   ├── ir/                    # 스키마(pydantic), 검증, freeze, 캐시
│   ├── adapters/units/        # as_unit_en.py (규칙) / llm_segmenter.py (v1)
│   ├── extractors/            # fluency.py prosody.py discourse.py content.py
│   ├── llm/                   # backend.py api_anthropic.py local_exaone.py
│   ├── scoring/               # gate.py subscore.py aggregate.py calibrate.py
│   ├── report/                # html_report.py (M8)
│   └── corpus/                # sandi.py — S&I reference-materials 파서 (M6)
├── scripts/                   # smoke_test.py si_anchor_table.py check_baseline.py record_baseline.*
├── webapp/                    # server.py + templates/index.html — 로컬 웹 UI (사용자 관점,
│                               #   CLI/practice.py와 분리된 진입점. M8 이후 추가)
├── tests/                     # fixture IR json으로 오디오 없이 테스트
│   └── fixtures/ir/*.json  fixtures/sidecar/*.npz  # "frames/"란 이름은 .gitignore와 충돌하니 금지
└── data/                      # audio/ ir/ frames/ baseline/  (gitignore)
    └── baseline/baseline_2026-09-04/  # ★동결(chmod a-w). 재현 불가 자산 — 수정 시 복사본 사용
```

## 6. 환경 (확정)

- HW: RTX 4060 Ti 16GB VRAM, 호스트 32GB DDR5 — **단, WSL2 게스트에는 기본 15GB만 할당됨**
  (2026-09-04 확인). 모델 로딩이 빠듯하면 Windows `.wslconfig`에 `memory=24GB` 지정 필요.
- 실행 환경: WSL2 Ubuntu, python 3.12 venv (uv 관리). conda base(3.14)는 ASR 스택 휠이 없어 사용 안 함.
  SANDI 워크스페이스의 conda 환경(`sandi-all` 3.10 / `sandi-dd` 3.8)과는 분리 — 코퍼스는 읽기 전용으로만 참조.
- ASR: WhisperX (faster-whisper 백엔드) large-v3 float16, 배치 8~16
- 음향: Parselmouth(Praat). 고도화 시 openSMILE eGeMAPS
- **CUDA 12 + cuDNN 9 조합을 lock 파일로 초기 고정** (faster-whisper 최다 장애 원인)
- 내용 judge: **기본 API(Claude)**, 옵션 local EXAONE 3.5 7.8B q4 (오프라인/비용 실험용;
  16GB 양자화 모델은 채점 일관성 부족 우려 — IR-spec §9)

## 7. 마일스톤 (Claude Code 작업 순서)

- **M0** 환경: venv/uv + lock, `scripts/smoke_test.py` — 샘플 wav → 단어 타임스탬프 + F0 출력
- **M1** IR: pydantic 스키마, 생성기(§3 순서), npz 사이드카, sha256 캐시, fixture 3건,
        `configs/fillers.en.yaml`(최소 필러 목록 — `tokens.is_filler` 판정에 필요, §5 저장소 구조가
        요구하지만 이전까지 M1 항목에 빠져 있었음). **주의**: 여기서 만드는 `units_adapter`는
        M4 이전의 잠정본이다 — M4가 `as_unit_en` 실 구현을 넣으면 어댑터 버전을 올리고 캐시·fixture
        전체를 재생성해야 한다(R1 불변성 때문에 기존 IR을 고쳐 쓸 수 없음). fixture의
        `speaker_ref.src`는 전부 첫 세션이므로 `self_session`으로 채울 것(IR-spec §2 예시의
        `rolling_10_sessions`를 그대로 베끼지 말 것)
- **M2** 유창성 추출기 (IR-only): mlr_sec, filler_per_min, pause_rate, articulation_rate + 단위 테스트
- **M3** LLM 백엔드 모듈: Protocol + api/local 구현 + self-consistency + judge_backend 기록
- **M4** 담화 추출기 + as_unit_en (clauses_per_unit, tense_coverage)
        — opic_ih_v1 루브릭의 discourse 차원이 여기서 채워짐 (M5보다 먼저 필요, §10 결정 로그 참고)
- **M5** 과제 생성기 v0(IH 겨냥 문항 20개 yaml) + 유효성 게이트 + 규칙 채점 체인(identity)
        → **CLI 연습 루프 완성** (녹음→채점→피드백 1사이클, opic_ih_v1 전체 차원 사용 가능)
- **M6** S&I 인제스트 → `si_anchor_table.py` (점수대 분포 → 루브릭 lo/hi 갱신) + units F1 검증
- **M7** 운율 추출기 (F0 범위, 하강 종결 비율, 강도) — speaker_ref 정규화 적용
- **M8** ridge Calibrator (S&I 라벨) + 리포트 UI

각 마일스톤 완료 조건: 테스트 통과 + CLAUDE.md 결정 로그 갱신.

## 8. 금지사항 (anti-goals)

1. IR 필드 무단 추가 금지 — §3의 2질문 심사 없이 넣지 않는다
2. 조용한 0 금지 — 의존성 미충족·파싱 실패는 반드시 명시적 오류
3. 라벨 없는 회귀 보정 금지 — M6 전 Calibrator는 identity 고정
4. 발음·문법 오류 지표 과투자 금지 — 3차에서 폐기됨
5. judge 백엔드 교체 시 기존 보정 이월 금지
6. IR 생성 후 수정 금지 (불변성 R1)
7. `ir_version` 상승은 설계 재검토 후에만

## 9. 사람(사용자)이 할 일 — 코드 밖 작업

- [x] ~~S&I Corpus 2025 비상업 라이선스 신청~~ — 불필요, 코퍼스가 이미 로컬에 있음
      (`~/sandi_workspace/`, 2026-09-04 확인)
- [x] **베이스라인 녹음** (2026-09-04 완료·동결): IH형 문항 10개, `data/baseline/baseline_2026-09-04/`
      — 다시 못 만드는 before 데이터. 검수 결과·주의사항은 `HANDOFF.md` §1 참조
- [ ] **M5 완료(2026-09-08)** — `scripts/practice.py`로 매일 연습 루프 사용 시작 가능.
      사용법: `python scripts/practice.py --audio <녹음.wav> --prompt_id <configs/prompts/opic_ih_v0.yaml의 id>`
      (선택: `--roomtone <조용한방.wav>`로 SNR 정확도 개선, `--no_content`로 API 호출 없이
      fluency/discourse만). 단, discourse_range 등 차원 점수의 **절대값은 아직 무의미**함
      (M6 전까지 루브릭 lo/hi가 placeholder) — 지금은 raw_features(원시 지표)의
      날짜별 추이를 보는 용도로 쓸 것
- [ ] **M8 완료(2026-09-08)** — CLAUDE.md §7의 M0~M8 전 마일스톤 완료. OPIc 재응시로
      개인 성공 기준(IH) 검증 가능. 단, RidgeCalibrator는 S&I dev-P1(마크 2.0~5.0) 표본만
      학습해서 IL 수준 종합점수 절대값은 아직 못 믿음(§10) — 재응시 성적과 비교해볼 좋은
      기회이자, 표본을 낮은 점수대까지 넓혀야 하는 이유이기도 함
- [ ] **로컬 웹 UI 완료(2026-09-08)** — `python webapp/server.py`(먼저 `.env` 로드,
      content judge까지 쓰려면) → `http://localhost:5000`. 문항 선택 → 녹음 →
      저장 버튼 → 목록에서 평가 버튼 → 리포트. CLI(`practice.py`)는 개발/실험용으로
      그대로 유지, 이건 매일 쓰는 사용자 관점 전용 (§10 참고)

## 10. 결정 로그

| 날짜 | 결정 | 근거 |
|---|---|---|
| 2026-09-01 | ASR = Whisper large-v3, 정렬 = WhisperX | 단어 타임스탬프 sub-100ms 필요 |
| 2026-09-01 | frames 사이드카 npz | JSON 비대화 방지 |
| 2026-09-01 | units 1차 = 규칙 기반 as_unit_en | 결정론·비용 0, LLM 분할기는 v1 옵션 |
| 2026-09-01 | 실행 환경 = 로컬 GPU (4060 Ti 16GB) | 전 파이프라인 로컬 가능 |
| 2026-09-01 | LLM judge = 백엔드 교체형 (local EXAONE / API) | 비용·프라이버시·품질 트레이드오프를 설정으로 |
| 2026-09-01 | 1차 검증 데이터 = S&I Corpus 2025 | 자유발화+총체점수+비유창성 라벨의 유일 조합 |
| 2026-09-03 | 내용 judge 기본 백엔드 = API(Claude), local EXAONE은 옵션 | CLAUDE.md §6과 IR-spec §9 표기 불일치 발견·해소. M4(당시 M5)의 연습 루프부터 채점 일관성이 신뢰도에 직결 |
| 2026-09-03 | 마일스톤 순서 변경: 담화 추출기(구 M5)를 과제생성기+연습루프(구 M4)보다 먼저 수행 | opic_ih_v1 예시 루브릭이 discourse 차원을 포함하는데, 구 순서대로면 "CLI 연습 루프 완성" 시점에 discourse.* 피처가 없어 루브릭을 그대로 못 돌리는 모순 발견 |
| 2026-09-04 | 베이스라인 캡처 = AKG USB-C 유선 인라인 마이크, 48kHz mono 16-bit | BT HFP는 대역폭 8~16kHz로 잘려 F0·강도 분석 불가 |
| 2026-09-04 | IR 생성기는 frames 계산 전 DC 오프셋 제거 의무 (M1 착수 시 반영) | 캡처 체인이 +114 LSB DC를 얹음. 미제거 시 노이즈 플로어가 15dB 이상 과대평가됨(실측: 12dB→제거 후 22dB) |
| 2026-09-04 | 실행 환경 = WSL2 Ubuntu, python 3.12 venv(uv 관리) | conda base가 3.14라 ASR 스택(torch/faster-whisper/whisperx) 휠 없음. SANDI conda 환경과 분리해 numpy 핀 등 제약 충돌 방지 |
| 2026-09-04 | IR에 `units_adapter` 필드 신설 (`asr.engine/align`과 대칭) | 캐시 키(§3)가 참조하는 필드가 스키마에 없던 R3 구멍. 소비자 2+(캐시, 리포트 provenance, M6 F1 검증)가 필요해 §3 심사 통과 |
| 2026-09-04 | IR-spec §1 생산자 목록에서 MFA 음소 정렬 제외 | 발음 지표는 3차에서 폐기 자산(anti-goal #4)이라 소비자가 없음 |
| 2026-09-04 | M0 완료: uv+python 3.12 venv, torch 2.8.0+cu128/cuDNN 9.10.2.21 lock(`requirements.lock.txt`), `scripts/smoke_test.py` 통과 | ASR(WhisperX large-v3)+wav2vec2 정렬+Parselmouth F0 도구 체인이 실제로 동작함을 GPU에서 확인 |
| 2026-09-04 | 관찰(M1 반영 필요): large-v3가 저음량·DC바이어스 구간에서 환각 단어를 생성함 확인 | `p_intro_01.wav` smoke test에서 VAD(silero)가 27.5초 중 거의 전체를 "음성"으로 판단, 실제 발화가 드문드문한데도 "silence"라는 단어 자체를 포함해 앞뒤가 안 맞는 단어들을 출력. DC 오프셋 제거(§10 위 항목)와 녹음 게인 상향이 이 문제를 줄이는지 M1에서 재검증 필요 |
| 2026-09-05 | DC 오프셋 제거 위치 정정: frames(Parselmouth) 직전이 아니라 캡처 직후 공유 전처리로 적용, ASR 입력에도 동일한 정제 파형 공급 | Fable 5.1 M1 리뷰: `whisperx.load_audio(path)`를 그대로 쓰면 ffmpeg가 원본(DC 낀) 파일을 재로드해 위 환각 재검증 자체가 무효화됨. `scripts/smoke_test.py`가 정확히 이 함수를 쓰고 있어 M1 생성기는 원본을 직접 읽어 DC 제거 후 48kHz(Parselmouth)/16kHz(WhisperX) 두 갈래로 공급해야 함 |
| 2026-09-05 | M1의 `units_adapter`는 잠정본(placeholder)으로 확정 — M4가 `as_unit_en` 실 구현을 넣는 순간 어댑터 버전을 올리고 캐시·fixture 전체를 재생성 | Fable 5.1 M1 리뷰: M1(IR freeze 필요)과 M4(as_unit_en 실 구현) 사이에 숨은 순환 의존 발견. R1(불변성) 때문에 기존 IR의 units 필드를 나중에 고쳐 쓸 수 없어 재생성 외엔 방법이 없음 |
| 2026-09-05 | fixture용 frames 사이드카 디렉토리는 `tests/fixtures/sidecar/`로 명명 (`frames/`라는 이름 금지) | `.gitignore`의 `frames/` 패턴이 슬래시 없이 전체 깊이에 매칭되어 `tests/fixtures/frames/*.npz`를 두면 git이 조용히 무시함 (Fable 5.1 M1 리뷰에서 발견) |
| 2026-09-05 | 재검증 결과: DC 오프셋 제거만으로는 ASR 환각이 사라지지 않음(가설 기각) | M1 fixture 생성 시 `p_intro_01`(내부 쉼이 유독 긴 파일)에서 DC 제거·ASR 입력 경로 수정 후에도 "silence" 환각 단어가 그대로 남음(정렬 신뢰도 0.908로 오히려 높게 나와 신뢰도 필터링으로도 못 거름). 반면 `p_narr_04`/`p_rp_09`는 정상적인 전사였음 — 이 문제는 DC/SNR이 아니라 파일별 내부 무음 길이와 상관관계가 있어 보임. M2/M4에서 완화책(예: whisper no_speech/logprob 임계값 튜닝, VAD 파라미터 조정) 검토 필요, 미해결로 남김 |
| 2026-09-07 | resemble-enhance denoiser(--denoise_only)를 파이프라인에 채택하지 않기로 함 | 격리 venv(`.venv-denoise`, python 3.11 — torch==2.1.1 exact pin이라 3.12 불가, cuDNN 8.9.2로 메인 venv의 cuDNN9 lock과 무관하게 격리됨)에서 `p_intro_01.wav`로 실측: denoise 후에도 "silence" 환각이 그대로 남았고, 오히려 단어 수가 13→8개로 줄고 신뢰도도 낮아짐(peak/RMS는 원본과 거의 동일해 실제 노이즈 제거 효과는 미미했던 것으로 보임). 환각은 전처리로 해결할 문제가 아니라는 근거가 하나 더 늘었다 — M2/M4에서 다른 방식(Whisper 세그먼트의 no_speech_prob 등) 검토 |
| 2026-09-07 | M2 유창성 지표 4개(mlr_sec/filler_per_min/pause_rate/articulation_rate)의 정확한 공식을 확정 — CLAUDE.md/IR-spec 어디에도 안 적혀 있어 `src/extractors/fluency.py` docstring에 정의(전부 speaking_span=첫 토큰~마지막 토큰 기준으로 통일) | 추출기는 `ir.units`(M1 잠정본)를 참조하지 않고 `ir.pauses`만으로 run을 구성하도록 설계 — M4의 units_adapter 재생성과 무관하게 유지되도록 함 |
| 2026-09-07 | 관찰: M1 fixture 3건의 실측 mlr_sec(0.76~1.16s)이 opic_ih_v1 루브릭 예시의 lo=2.0보다 한참 낮음 | §4.4의 lo/hi는 추측치라는 걸 실제 IL 데이터로 확인 — M6(S&I 앵커 테이블)이 필요한 이유가 숫자로 증명됨 |
| 2026-09-07 | local EXAONE 백엔드 = transformers+bitsandbytes(4bit), HF 리포 커밋 `496aef0`(transformers v5 대응 이전)으로 고정. ollama/llama-cpp-python은 채택 안 함 | ollama는 sudo+상주 서비스 필요. llama-cpp-python prebuilt wheel은 AVX512 전용이라 이 CPU(i7-13700, AVX2까지)에서 SIGILL. transformers+bnb는 최신 리포 커밋이 요구하는 신형 rope API(RopeParameters)가 우리 transformers 4.57.6과 안 맞았으나, 그 API 변경 직전 커밋으로 revision 고정하니 메인 venv 그대로 동작 — 실측 RAM 피크 ~6GB(15GB 한도 안), VRAM 5.6GB(예약 8.3GB, CLAUDE.md §6 추정과 일치) |
| 2026-09-07 | API 백엔드 구현 중 API 드리프트 발견: Sonnet 5/Opus 5/Fable 5 세대는 temperature/top_p/top_k가 전부 제거되어 지정 시 400 반환 | §4.3의 "temperature=0" 규칙은 api 백엔드엔 이제 적용 불가(모델이 파라미터 자체를 안 받음) — local 백엔드(do_sample=False)엔 그대로 유효. "JSON 스키마 강제"는 프롬프트 지시 대신 `output_config.format`(json_schema)으로 구현 — 서버가 유효성을 보장해 우리 쪽 파싱 실패 케이스가 크게 줄어듦 |
| 2026-09-08 | `as_unit_en_v0` 실 구현 완료(spaCy en_core_web_sm, trf 아님) — M1 잠정본을 대체, M1 fixture 3건 재생성 | finite 판정은 헤드 자신뿐 아니라 aux 자식의 VerbForm=Fin도 봄(예: "will go"는 go=Inf지만 will=Fin) — 실측 없이 헤드만 봤으면 modal 문장을 전부 놓쳤을 것. en_core_web_trf 업그레이드는 M6 F1 검증 결과 보고 판단 |
| 2026-09-08 | 관찰: p_intro_01의 clauses_per_unit(0.12)이 루브릭 lo=1.0보다 극단적으로 낮음(대부분 유닛이 finite clause 0개) | 버그 아님 — 유닛별 텍스트 직접 확인 결과 "place"/"bicycle"처럼 정말로 절 구조가 없는 고립 단어들(§4.2 "양쪽 쉼≥0.5s 고립 조각" 규칙대로 독립 유닛 유지). M0에서 이미 확인된 이 파일의 낮은 발화 품질과 일치 |
| 2026-09-08 | 관찰: p_narr_04에서 "I go to Japan Osaka with my ex-girlfriend"(과거 여행 서술)가 tense=present로 정확히 잡힘 → 3개 fixture 전부 tense_coverage=0.33(present만) | CLAUDE.md §1의 핵심 가설("현재→3시제 전환이 IL→IH 병목")을 실제 데이터로 확인 — 화자가 과거 사건을 현재시제로 서술하는 패턴이 discourse 추출기로 정량 포착됨 |
| 2026-09-08 | 유효성 게이트 DEGRADED 기준 확정: FAIL 아니지만 snr_db<15(check_baseline.py와 동일 기준) 또는 clipping_ratio>0 | 첫 리뷰(2026-09-03)에서 미정으로 남겨뒀던 항목. FAIL은 validity의 min_duration/min_tokens/min_asr_conf만 사용 |
| 2026-09-08 | content 차원을 backend 없이 건너뛸 때 overall은 남은 차원 가중치 비율로 재정규화(전체 1.0으로 안 나눔) | API 키 없는 오프라인 실행에서도 fluency/discourse만으로 부당하게 낮은 종합점수가 나오지 않게 함. missing_dims에 명시적으로 기록(조용한 0 금지) |
| 2026-09-08 | practice.py(M5 CLI 루프)의 speaker_ref는 응답 1건만으로 self_session 계산 — 세션 전체 집계·`data/profiles/` 영속 저장은 아직 안 만듦 | 매일 여러 응답을 모아 쓰는 시점(운율 정규화가 실제로 필요해지는 M7)에 맞춰 다시 볼 계획. 지금 만들면 추측성 코드 |
| 2026-09-08 | M5 CLI 연습 루프 실제 라이브 확인(p_narr_04.wav, roomtone 포함, api.anthropic content judge) — ASR→IR→fluency+discourse+content→게이트→보정→리포트 1사이클 성공 | discourse_range 점수가 0.002로 나옴 — 버그 아니고 M4/M2에서 이미 확인한 lo/hi 미보정(placeholder) 문제가 실제 CLI 리포트에도 그대로 드러남. M6에서 해결 예정 |
| 2026-09-08 | M6 units F1 검증 결과: **목표 F1≥0.7 미달성** — dev-asr 200개 샘플, 단어 인덱스 기준(시간 오차 배제) 최고 F1=0.369(strong=0.6s, weak=0.15s, 접속부사 확장, 고립조각 예외 제거). §4.2가 예정한 "그리드 탐색"으로는 해결 안 됨 | 3단계 진단: ①시간 기반 F1(STM 타임스탬프)은 F1≈0.10으로 훨씬 낮았으나 원인은 임계값이 아니라 tolerance(0.3s)가 STM 타임스탬프 정밀도(거리 중앙값 0.48s)에 비해 너무 빡빡했던 것 — `annotations/dev-trans-ref.json`의 단어 단위 `speech-unit-statement` 태그로 재측정하니 F1 0.10→0.35로 즉시 개선. ②그런데도 0.7에 한참 못 미침 — 파일당 우리 유닛 7.06개 vs S&I 2.87개로 우리가 2.5배 과분절. ③임계값·접속사 목록·고립조각 예외를 다 조정해도 F1이 0.35~0.37에서 천장을 침 → **근본 원인은 알고리즘 구조**: "쉼으로 먼저 자르고 그 안에서 spaCy로 절 세기" 방식은 쉼 없이 이어 말하는 절 경계를 원천적으로 못 찾음(§4.2 "알려진 한계"가 이미 예견한 문제였음, 다만 영향이 예상보다 훨씬 큼) |
| 2026-09-08 | as_unit_en_v0에 `ALLOW_ISOLATED_FRAGMENTS` 플래그 추가(기본 True, §4.2 명세 그대로 유지) — False가 F1 소폭 개선을 보였지만 확신 부족해 기본값은 안 바꿈 | 향후 v1 재설계(전체 발화를 spaCy로 통으로 파싱해 의존구문 트리에서 직접 절 경계를 뽑는 방식)의 실험 스위치로 코드에 남겨둠. 지금 값 튜닝으로는 F1 0.7 도달 불가능하다는 게 확인됐으므로, 실제 개선은 별도 마일스톤 과제로 미룸 |
| 2026-09-08 | M7 운율 지표 3개의 정확한 공식 확정(§7엔 이름만 있음) — f0_range_st(화자 median 기준 반음, 10-90 백분위), falling_terminal_ratio(유닛 종결부 300ms 선형회귀 기울기 부호), intensity_variability(유성구간 intensity_db 표준편차 — 레벨이 아니라 변동성 선택) | frame 인덱스→시간은 `t≈i*step`로 근사(정확한 Praat 프레임 중심 오프셋은 저장 안 함) — M1의 pitch/intensity 배열 길이 truncate 정밀도 수준과 일관됨. `ir.frames` 사이드카를 실제로 소비하는 첫 추출기 |
| 2026-09-08 | 관찰: p_intro_01(가장 halting하다고 반복 확인된 파일)의 f0_range_st가 3건 중 최소(3.76 vs 6.29/7.53) | 정성적 판단(가장 단조롭고 위축된 발화)과 정량 지표가 일치 — M2 mlr_sec, M4 discourse 때와 같은 패턴으로 지표의 타당성이 또 한번 교차검증됨 |
| 2026-09-08 | RidgeCalibrator 설계: 다차원 통합 회귀가 아니라 **차원별 독립 1피처 ridge**(raw_dim_score→mark_normalized) | Calibrator.apply()가 dims와 같은 키의 dict를 돌려줘야 하는 계약과 자연히 맞음. N=30에서 다차원 회귀는 과적합 위험 큼. content는 학습 데이터에 없어(SLA 마크셋에 LLM judge 안 돌림) 계수 없이 identity로 통과 — §4.3 "judge 백엔드 교체 시 보정 이월 금지"와도 일치 |
| 2026-09-08 | 계수 파일(configs/calibration/ridge_opic_ih_v1.json)은 코드가 아니라 데이터로 git 커밋 — RidgeCalibrator는 적용만 하고 학습은 안 함(sklearn을 런타임 의존성에서 뺌) | scripts/train_ridge_calibrator.py가 오프라인으로 1회 학습. 결과: discourse_range r=+0.568(개별 feature 상관보다 높음 — 두 feature 결합이 더 나은 예측자), fluency r=+0.078(약함, filler_per_min의 낮은 상관에 희석됨). 종합(가중평균) r=+0.560, n=30 |
| 2026-09-08 | RidgeCalibrator 한계 실측 확인: raw_range 기반 외삽 경고로는 "학습 집단에 없던 하위 모집단"(우리 IL baseline < S&I dev-P1 최저 마크 2.0) 문제를 못 잡음 | normalize()가 원점수를 이미 [0,1]로 클램프해서 범위 체크가 사실상 상시 통과함(실측: raw_range가 우연히 [0,1] 전체를 덮음). IL 수준 화자의 종합점수 절대값은 표본을 낮은 점수대까지 넓히기 전엔 신뢰하지 말 것 — RidgeCalibrator/practice.py docstring에 명시 |
| 2026-09-08 | M8 리포트 UI: `src/report/html_report.py` — 외부 CDN 없는 단일 정적 HTML(인라인 CSS), `practice.py --html_report` | CLAUDE.md §5가 처음부터 비워뒀던 `src/report/` 자리를 채움. Artifact가 아니라 로컬 프로젝트 파일로 구현(claude.ai 세션 산출물이 아니라 앱 자체 기능이라서) |
| 2026-09-08 | M8 이후 추가: 로컬 웹 UI(`webapp/server.py` + Flask) — CLI(`practice.py`)와 완전히 분리된 "사용자 관점" 진입점, 둘 다 같은 `src/` 파이프라인 재사용 | 사용자가 "설계와 사용 관점을 구분해달라"고 명시적으로 요청 — 녹음 저장(버튼)과 채점 실행(버튼)을 별개 동작으로 분리. WhisperX/LLM 백엔드는 서버 시작이 아니라 **첫 평가 요청 시점**에 지연 로드(`_ensure_backends_loaded()`) — 서버를 띄워만 두고 안 쓰면 GPU 메모리를 안 잡아먹게 |
| 2026-09-08 | webapp 녹음 저장 형식: 브라우저 MediaRecorder가 주는 webm을 ffmpeg로 wav 변환 후 저장 | soundfile이 webm/opus를 직접 못 읽음. 변환은 저장 시점 1회만 하고 이후 파이프라인은 기존 wav 경로 그대로 재사용 |
| 2026-09-08 | webapp 라이브 검증(curl로 브라우저 없이): 저장→평가(content judge 포함, 3차원 전부)→리포트 조회→삭제 전부 성공. 자동 테스트(`tests/test_webapp.py`)는 ASR/LLM 로딩이 필요 없는 라우트만 커버(무거운 `/evaluate` 자체 로직은 라이브로만 확인, 404 분기만 유닛테스트) | 서버 프로세스를 `.env` 로드 없이 먼저 띄웠다가 content judge가 비활성인 걸 보고 재확인 — 각 프로세스는 자기 시작 시점의 환경변수만 가짐(이 세션의 다른 셸에서 나중에 source해도 이미 뜬 서버엔 영향 없음). print()에 `flush=True` 안 붙이면 파일로 리다이렉트했을 때 로그가 안 보이는 것도 이번에 확인 |

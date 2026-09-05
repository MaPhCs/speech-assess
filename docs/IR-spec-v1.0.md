# IR 명세서 v1.0 (확정)

발화 평가 파이프라인의 중간 표현(Intermediate Representation) 계약 문서.
상태: **v1.0 확정** — 2026-09-01, 결정 3건(Q1~Q3) 반영 완료. 이후 스키마 변경은 §5-R2 적용.

---

## 1. 목적과 위치

IR은 생산자(정렬 계층)와 소비자(특징 추출기)를 분리하는 **유일한 경계**다.

- 생산자: 영어 정렬(wav2vec2-en), 한국어 정렬(wav2vec2-ko) — 단계마다 교체됨
  (음소 정렬(MFA)은 소비자가 없어 목록에서 제외 — 2026-09-04, CLAUDE.md §10)
- 소비자: 유창성·운율·담화·내용 추출기 — IR만 읽음, 코드 무변경이 목표
- 분석 단위: **응답(response) 1건** = 문항 1개에 대한 발화 1회

목표 불변식: 1차(en)→3차(ko) 전환에서 `ir_version`은 바뀌지 않는다.
바뀌는 것은 `lang`과, 어떤 어댑터가 값을 채웠는가뿐이다.

## 2. 스키마

```json
{
  "ir_version": "1.0",
  "response_id": "r_0293",
  "created_at": "2026-09-01T14:20:00+09:00",
  "lang": "en-US",

  "prompt": {
    "id": "p_example_01",
    "text": "Tell me about a problem you had while traveling and how you solved it.",
    "task_type": "narrate_past_complication",
    "target_level": "IH"
  },

  "audio": {
    "path": "audio/r_0293.wav",
    "sha256": "9f2c…",
    "duration_sec": 62.4,
    "sr": 16000,
    "snr_db": 24.1,
    "clipping_ratio": 0.001
  },

  "asr": {
    "engine": "whisperx-large-v3",
    "align": "wav2vec2-en",
    "mean_conf": 0.91
  },

  "tokens": [
    {"i": 0, "text": "So", "t0": 0.20, "t1": 0.38, "conf": 0.97, "is_filler": false}
  ],

  "pauses": [
    {"t0": 1.50, "t1": 1.92, "dur": 0.42, "loc": "inter_clause"}
  ],

  "frames": {
    "step": 0.01,
    "store": "sidecar",
    "path": "frames/r_0293.npz",
    "sha256": "1ab3…",
    "arrays": ["f0_hz", "voiced", "intensity_db"]
  },

  "units_adapter": "as_unit_en_v0",
  "units": [
    {"id": "u1", "type": "AS-unit", "t0": 0.20, "t1": 5.10,
     "token_range": [0, 14], "clauses": 2, "tense": ["past"]}
  ],

  "speaker_ref": {
    "f0_median_hz": 112.0,
    "f0_iqr_st": 4.2,
    "src": "rolling_10_sessions"
  }
}
```

> **주의 (2026-09-05)**: 위 예시의 `prompt.id`는 일부러 실제 프로젝트 문항 ID와 겹치지 않는
> `p_example_01`을 씁니다. 과거 버전은 `p_narr_04`를 썼는데, `configs/prompts/baseline_v0.yaml`의
> 실제 `p_narr_04`는 이 텍스트가 아니라 다른 문항(`p_narr_05`)의 텍스트였습니다. fixture나 코드를
> 만들 때 이 예시 JSON을 손으로 베끼지 말고 항상 `configs/prompts/*.yaml`에서 실제 값을 읽어올 것
> (Fable 5.1 M1 리뷰에서 발견, CLAUDE.md §10).

## 3. 필드 정의

| 필드 | 채우는 주체 | 존재 이유 (포함 기준) |
|---|---|---|
| `prompt` | 과제 생성기 | 자기 완결성. 내용 추출기가 "무엇을 물었나" 없이 동작 불가 |
| `audio.path/sha256` | 캡처 계층 | 원파형 필요 추출기(`requires: audio`)의 명시적 진입점. sha256으로 IR-오디오 짝 검증 |
| `audio.snr_db/clipping` | 정렬 계층 | 유효성 게이트(채점 체인 ①)의 입력 |
| `asr.engine/align` | 정렬 계층 | 감사(audit). 점수 변동의 원인이 모델 교체인지 특정 |
| `tokens` | 정렬 계층 | 소비자 3+ 공유. `is_filler`는 언어별 필러 사전(config)으로 판정 |
| `pauses` | 정렬 계층 | 소비자 2+ 공유. 무음 > 0.25s 기준(설정값). `loc`은 units 이후 채움, units 부재 시 `"unknown"` |
| `frames` | 정렬 계층 | 연속 신호는 한 번만 계산해 공유. `voiced` 마스크 필수(무성 구간의 F0 오염 방지). **저장: 사이드카 npz 확정(Q1)** |
| `units` | **언어 어댑터** | 언어 의존성의 유일한 기입 지점. en=AS-unit 규칙 기반(§8), ko=어절/절(3차 연구 과제) |
| `units_adapter` | 언어 어댑터 | R3 자기완결성 구멍 메움: 캐시 키(§6)와 리포트 provenance가 "어떤 어댑터가 units를 채웠나"를 알아야 함. `asr.engine/align`과 대칭 구조 (2026-09-04 신설) |
| `speaker_ref` | 프로필 저장소 | 정규화 기준선은 데이터지 로직이 아님. 모듈별 기준선 불일치 방지 |

**넣지 않는 것**: jitter·shimmer·HNR(운율 추출기 내부, 원파형에서 계산),
점수·등급·루브릭 차원값(IR은 관측, 점수는 해석), 추출기 전용 중간값 일체.

## 4. 포함 기준 (신규 필드 추가 시 매번 심사)

1. 소비자가 **둘 이상** 필요로 하는가?
2. 소비자들이 각자 계산하면 **서로 달라질 위험**이 있는가?

둘 다 "아니오" → 추출기 내부로. 이 심사를 건너뛰면 IR은 쓰레기통이 되고
모래시계의 허리가 굵어져 분리가 무너진다.

## 5. 계약 규칙

- **R1 불변성** — IR은 생성 완료 후 읽기 전용. 추출기는 필드 추가·수정 금지.
  (수정 허용 시 실행 순서가 결과를 바꿔 "독립 플러그인"이 거짓이 됨)
- **R2 버전 정책** — 스키마 변경 = `ir_version` 상승 = 설계 실패 신호로 간주하고 재검토.
  값·어댑터 교체는 버전 무관.
- **R3 자기 완결성** — IR 1건 + (필요시 오디오)만으로 채점 전체 재현 가능해야 함.

## 6. 생성 순서 (freeze 이전의 내부 파이프라인)

```
캡처 → [ASR+정렬(WhisperX)] → [frames 추출(Parselmouth) → npz 기록]
     → [units 어댑터] → [pauses.loc 부여] → [speaker_ref 부착] → sha256 → freeze
```

freeze 이후는 §5-R1 적용. 캐시 키 = `sha256(audio) + ir_version + asr.engine + align + units_adapter`.

## 7. 소비자 인터페이스 (참조)

```python
class Extractor(Protocol):
    name: str            # "fluency.temporal"
    requires: set[str]   # {"tokens", "pauses"} — "audio" 선언 시 원파형 접근 허용
    lang_scope: str      # "*" | "en" | "ko"
    def extract(self, ir: IR) -> dict[str, float]: ...
        # 반환: 네임스페이스 평평한 float. 예: {"fluency.mlr_sec": 4.2}
```

- 의존성 미충족 시 **명시적 실패** (조용한 0 반환 금지)
- IR-only 추출기(이식성 高)와 audio 추출기(무거움)의 두 등급이 자연 형성됨. 후자 최소 유지.

## 8. units 어댑터 `as_unit_en` v0 명세 (Q2 확정: 규칙 기반)

AS-unit = 독립절 1개 + 그에 종속된 절/구 (Foster et al. 기준을 실용 근사).

**분할 규칙 (순서 적용)**
1. 후보 경계 생성: 쉼 ≥ 0.5s. 추가로, 등위 접속사(and/but/so/then/because) 직전 쉼 ≥ 0.25s도 후보.
2. spaCy(en_core_web_trf 권장, 최소 en_core_web_sm) 의존 구문 분석으로
   각 후보 구간의 정형절(finite clause) 수 계산: ROOT 동사 + finite한 advcl/ccomp/relcl/conj.
3. 병합: finite 동사가 없는 조각(sub-clausal)은 직전 유닛에 병합.
   예외 — 양쪽 쉼 ≥ 0.5s로 고립된 sub-clausal은 독립 AS-unit으로 인정(정의 준수).
4. `clauses` = 유닛 내 finite clause 수. `tense` = spaCy morph의 Tense 피처
   + will/be going to 미래 표지 규칙으로 {past, present, future} 집합 기록.
5. 필러 토큰(`is_filler: true`)은 절 계산과 접속사 판정에서 제외.

**검증 계획**: S&I 수동 전사 서브셋(약 55h)의 문장 경계와 자동 분할의 경계 일치율(F1) 측정.
F1 < 0.7이면 임계값(0.5s/0.25s) 그리드 탐색 후 재측정. 결과를 이 문서 부록에 기록.

**한계 명시**: 규칙 기반은 빠른 발화의 무쉼 연결절에서 과소분할함.
이는 v0의 알려진 한계이며, 유닛 길이 지표가 과대평가될 수 있음을 리포트 해석 시 감안.

## 9. 실행 환경 프로필 (Q3 확정: 로컬 GPU)

- HW: RTX 4060 Ti 16GB VRAM / 32GB DDR5 RAM
- ASR: faster-whisper 백엔드 large-v3, float16 (~5GB VRAM), 배치 8~16 권장
- 정렬: wav2vec2 영어 정렬 모델 (경량, 동시 상주 가능)
- **환경 고정**: CUDA 12 + cuDNN 9 조합을 초기에 잠그고 requirements를 lock 파일로 관리
  (faster-whisper 계열의 최다 장애 원인이 버전 불일치)
- S&I 배치 처리: 점수 라벨이 있는 서브셋 우선 처리 → IR 캐시 구축 → 앵커 테이블 작업
- 내용 judge: 로컬 LLM 대신 API 호출 (16GB 양자화 모델은 채점 일관성 부족)

## 10. 확정된 주변 결정

- `speaker_ref` 콜드스타트: 첫 세션은 해당 세션 전체로 계산(`src: "self_session"`),
  10세션 누적 후 `rolling_10_sessions`로 전환
- 필러 사전: 언어별 config 파일(en: um/uh/like…, ko: 어/음/그/저기…), 소유는 정렬 계층
- 쉼 임계값 0.25s: 설정값으로 두고 앵커 테이블 작업 시 S&I 분포로 재검토

## 변경 이력

- v1.0 (2026-09-05): §2 예시의 `prompt.id`를 실제 프로젝트 ID와 겹치던 `p_narr_04`에서
  중립적인 `p_example_01`로 교체(텍스트가 실제 `p_narr_04`가 아닌 `p_narr_05`의 것이었음 —
  Fable 5.1의 M1 구현 계획 리뷰에서 발견). 필드 추가 없음, 스키마 변경 아님.
- v1.0 (2026-09-04): `units_adapter` 필드 신설(§2,§3) — HANDOFF에서 발견된 R3 구멍(캐시 키가
  참조하는 필드가 스키마에 없던 문제) 해소. §1 생산자 목록에서 소비자 없는 MFA 음소 정렬 제외.
  M1 구현 착수 전 수정이라 버전 상승 없이 v1.0 내에서 처리(R2 취지 — 이미 얼어붙은 실 데이터를
  깨는 변경이 아님).
- v1.0 (2026-09-01): Q1 사이드카 npz, Q2 규칙 기반 units(§8 신설), Q3 로컬 GPU(§9 신설) 확정. rc 졸업.
- v1.0-rc: 초안.

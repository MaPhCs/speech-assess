# HANDOFF — WSL에서 이어받기

작성: 2026-09-04. Windows 쪽 세션에서 여기까지 진행한 내용의 인계 문서.

**읽는 순서**: `CLAUDE.md`(SSOT) → `docs/IR-spec-v1.0.md` → 이 문서.
이 문서는 상태 보고이지 계약이 아니다. 충돌 시 `CLAUDE.md`가 우선한다.

**시작할 때 할 말**: "HANDOFF.md 읽고 M0부터 시작해줘" 정도면 된다.

---

## 1. 완료된 것

CLAUDE.md §9의 **사람이 할 일이 전부 끝났다.** 남은 것은 코드뿐이다.

| §9 항목 | 상태 |
|---|---|
| S&I Corpus 2025 라이선스 신청 | **불필요** — 이미 로컬에 있음 (아래 §4) |
| 베이스라인 녹음 10개 | **완료·동결** (2026-09-04) |
| M4 후 매일 연습 루프 | M4 대기 |
| M8 후 OPIc 재응시 | M8 대기 |

### 베이스라인 녹음 (재현 불가 자산)

`data/baseline/baseline_2026-09-04/` — **읽기 전용으로 동결됨** (`chmod -R a-w`).
수정이 필요하면 복사본을 만들 것. 원본 zip은 사용자가 별도 드라이브에 백업했다.

```
roomtone.wav + p_*.wav 10개 + session.md      87 MB
48 kHz / mono / 16-bit PCM,  AKG USB-C 유선 이어폰 인라인 마이크
```

검수 결과 (`scripts/check_baseline.py`): **10/10 사용 가능, 치명적 문제 없음.**

- SNR 19.8~23.9 dB (평균 22.3), 클리핑 0.000%, 포맷 전부 정상
- 총 발화 약 15분 40초

**앞으로 반영해야 할 3가지** (자세한 내용은 해당 `session.md`):

1. **DC 오프셋 +114 LSB (~-49 dBFS)가 전 파일에 있다.**
   IR 생성기(M1)는 frames 계산 전에 **반드시 제거**해야 한다(고역통과 또는 평균 제거).
   그대로 두면 `intensity_db`가 편향되고 무음 구간 RMS가 DC로 채워져
   노이즈 플로어가 15 dB 이상 과대평가된다. (실제로 검수 1차에서 SNR이
   12 dB로 잘못 나왔고, DC 제거 후 22 dB이 참값이었다.)
2. `p_habit_03.wav`는 녹음기 상한 180초에 걸려 **문장 중간에 잘렸다.**
   유일한 절단 파일. 담화·길이 지표 해석 시 감안할 것. 상한은 300초로 상향됨.
3. 녹음 레벨이 목표보다 낮다(피크 -15~-26 dBFS, 목표 -12~-6). 사용에는 지장 없음.

관찰: 발화 비율이 평균 **27.8%** (에너지 기반이라 과소평가지만 낮다).
사용자 주관 기록도 "9·10번은 내용은 있는데 영어로 풀기 어려웠다"였다.
IL→IH 병목이 아이디어가 아니라 담화 언어 자원이라는 CLAUDE.md §1-1의 전제와 일치한다.
M5 완료 후 `clauses_per_unit`·`tense_coverage` 실측치와 대조해 볼 것.

---

## 2. 저장소 현재 상태

```
~/speech-assess/
├── CLAUDE.md                            SSOT (Windows에서 복사, 내용 무변경)
├── HANDOFF.md                           이 문서
├── configs/prompts/baseline_v0.yaml     문항 10개. IR.prompt 4필드 호환. 파싱 검증 완료
├── docs/
│   ├── IR-spec-v1.0.md                  IR 계약 (무변경)
│   ├── baseline-recording-protocol.md   녹음 프로토콜 (PC 경로)
│   └── phone-recording-guide.md         녹음 프로토콜 (휴대폰 경로, 미사용)
├── scripts/
│   ├── record_baseline.ps1              Windows 녹음기. after 세션에 재사용
│   ├── record_baseline.bat              동일 기능, 실행 정책 우회용
│   ├── record_baseline.sh               mac/linux 판
│   ├── import_phone_recordings.sh       휴대폰 녹음 임포트 (미사용, after 대비 보존)
│   └── check_baseline.py                녹음 검수. numpy만 필요, ffmpeg 불필요
└── data/baseline/baseline_2026-09-04/   ★동결됨
```

`src/`, `tests/`, `configs/pipeline.yaml`, `configs/rubrics/` 등 CLAUDE.md §5의
나머지 구조는 **아직 없다.** M0부터 만들면 된다.

`configs/prompts/baseline_v0.yaml`의 10문항은 M4 과제 생성기(20문항)의 전반부로
재사용할 수 있다. 난이도 오름차순, 시제 유발 present 8 / past 4 / future 3.

---

## 3. 확인된 환경 — CLAUDE.md §6과 다른 점 있음

```
Ubuntu 26.04.1 LTS (WSL2),  user: math-ra304-01,  home: /home/math-ra304-01
GPU  : RTX 4060 Ti 16 GB — WSL에서 정상 인식. driver 566.36, CUDA 12.7 지원
디스크: home 906 GB 여유
설치됨  : git, curl, unzip, python3(3.14.4), miniconda3(base = python 3.14.7, numpy 2.5.2)
없음    : uv, ffmpeg, ffprobe, gcc, make, nvcc
```

### ⚠️ 문서와 어긋나는 것 두 가지

**(a) RAM이 15 GB다. CLAUDE.md §6은 32 GB라고 적혀 있다.**
호스트는 32 GB가 맞지만 WSL2는 기본적으로 절반만 할당한다.
CLAUDE.md §4.3의 "ASR large-v3 + EXAONE 7.8B 동시 상주" 계획은 VRAM 기준이라
당장 깨지지는 않지만, 시스템 RAM 15 GB는 모델 로딩·오디오 배치에서 빠듯하다.
필요하면 Windows에 `%UserProfile%\.wslconfig`를 만들어 올린다:

```ini
[wsl2]
memory=24GB
```

**(b) conda base가 python 3.14다. ASR 스택이 아직 지원하지 않는다.**
torch / faster-whisper / whisperx는 3.14 휠이 없다. **base를 쓰지 말 것.**
M0에서 python 3.11 전용 환경을 새로 만든다.

### SANDI 워크스페이스와의 관계

- `~/sandi_workspace/` (46 GB) — S&I Corpus 2025 + baseline-pipeline + scoring-tools.
  실체는 `~/jsp_proj/claude_code_session/sandi-corpus-2025/`이고 일부는 심볼릭 링크.
- `~/CLAUDE.md` (홈 레벨) — SANDI 워크스페이스 안내 문서.
  **`~/speech-assess`에서 Claude Code를 켜면 이 파일도 상위 컨텍스트로 함께 로드된다.**
  코퍼스 위치·환경 정보는 유용하지만, 충돌 시 `speech-assess/CLAUDE.md`가 우선이다.
- SANDI가 요구하는 conda 환경(`sandi-all` py3.10 / `sandi-dd` py3.8)은 **아직 생성되지 않았다**
  (현재 conda env는 `base` 하나뿐). M6에서 코퍼스를 다룰 때 필요해질 수 있다.
- **speech-assess 환경을 SANDI 환경 위에 얹지 말 것.** SANDI 쪽은 numpy 1.24.3 핀 등
  제약이 있어 WhisperX와 엮으면 M0의 "CUDA/cuDNN lock" 목표가 깨진다.
  코퍼스는 읽기 전용 데이터 소스로만 참조한다.

### 배포판에 딸려 온 미언급 자산

SANDI 배포판에 **SLA 베이스라인과 scoring-tools**가 포함되어 있다.
CLAUDE.md에는 언급이 없지만 M8 ridge Calibrator의 비교 기준선으로 쓸 수 있다.
M6/M8 진입 시 검토할 것.

---

## 4. 착수 전에 정해야 할 것

문서를 읽으면서 발견한 모순·구멍. **A와 B는 M1 전에 정해야 한다.**

### A. judge 백엔드 기본값 — 문서끼리 모순

- `CLAUDE.md` §4.3/§6: 기본 **local EXAONE 3.5 7.8B q4**, 옵션 API
- `docs/IR-spec-v1.0.md` §9: "내용 judge: 로컬 LLM 대신 **API 호출**
  (16GB 양자화 모델은 채점 일관성 부족)"

정반대다. SSOT 규칙상 CLAUDE.md(§4.3이 "신규 확정")가 이긴다.
**결정 후 IR-spec §9 마지막 줄을 고쳐야 한다.**

참고: 연습 루프는 하루 수십 회 호출이라 비용·프라이버시 면에서 local이 맞고,
M6 앵커 작업은 일관성이 중요해 API가 낫다. §4.3에 백엔드별 보정 분리 규칙이
이미 있으므로 둘 다 두고 용도별로 쓰는 것도 가능하다.

### B. units 어댑터 provenance — IR에 기록할 자리가 없다

캐시 키는 `sha256(audio) + ir_version + asr.engine + align + units_adapter`인데
(CLAUDE.md §3, IR-spec §6), **IR에는 `units_adapter`를 담는 필드가 없다.**
`asr.engine`/`asr.align`은 있는데 units만 빠졌다.

IR-spec §1이 "바뀌는 것은 `lang`과 어떤 어댑터가 값을 채웠는가뿐"이라고 선언하는데
정작 IR이 그걸 증명하지 못한다. R3(자기 완결성) 구멍이다.

필드 추가는 금지사항 1에 걸리므로 IR-spec §4의 2질문 심사를 거쳐야 한다.
선택지: ① `asr` 블록에 `units_adapter` 추가 ② 최상위 필드 신설
③ IR 밖 캐시 메타로 분리. ①이 가장 작은 변경으로 보이나 결정은 사용자 몫.

### C. Calibrator의 "고정 길이 벡터" — 특징 순서 정의가 없다

CLAUDE.md §4.1은 `dict[str, float]` 반환인데 주석은 "보정기가 고정 길이 벡터를 요구"한다.
그 순서를 고정하는 **feature registry가 어디에도 정의되어 있지 않다.**
M3~M8 사이에 필요하다. M2에서 첫 추출기를 만들 때 자리만 잡아두면 편하다.

### D. MFA 음소 정렬 — 소비자가 없다

IR-spec §1 생산자 목록에 MFA 음소 정렬이 있는데, CLAUDE.md는 발음 지표를
3차 폐기 자산으로 분류한다. 소비자 없는 생산자다. 목록에서 빼는 것이 맞아 보인다.

---

## 5. M0 착수 절차

목표(CLAUDE.md §7): venv/uv + lock, `scripts/smoke_test.py` — 샘플 wav →
단어 타임스탬프 + F0 출력.

문서에 적힌 것보다 할 일이 많다. uv·ffmpeg·빌드 도구가 전부 없다.

```bash
# 1) 시스템 패키지 (sudo 비밀번호 필요 — 사용자가 직접 입력해야 함)
sudo apt update
sudo apt install -y ffmpeg build-essential

# 2) uv
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc

# 3) python 3.11 프로젝트 환경 (conda base 3.14 는 쓰지 않는다)
cd ~/speech-assess
uv venv --python 3.11
source .venv/bin/activate
```

그 다음 CLAUDE.md §6의 최우선 경고를 처리한다 — **CUDA 12 + cuDNN 9 조합을
lock 파일로 고정.** faster-whisper 계열 최다 장애 원인이다. 여기서 안 잠그면
뒤 마일스톤이 전부 무너진다.

M0 완료 판정: 샘플 wav 하나로 단어 타임스탬프와 F0가 나오면 된다.
**샘플은 베이스라인에서 가져다 쓰면 된다** — 짧은 `p_intro_01.wav`(27.5초)가 적당하다.
동결되어 있으니 복사해서 쓸 것.

```bash
cp data/baseline/baseline_2026-09-04/p_intro_01.wav /tmp/smoke.wav
```

### git

`~/speech-assess`는 아직 git 저장소가 아니다. git은 설치되어 있다.
M0에서 `git init`하고 `.gitignore`에 `data/`, `.venv/`, `frames/`를 넣을 것
(CLAUDE.md §5가 `data/`를 gitignore 대상으로 명시).

---

## 6. 마일스톤 진행 중 잊지 말 것

- **M1 IR 생성기**: frames 계산 전 DC 오프셋 제거 (위 §1-1). 베이스라인 오디오가
  전부 DC를 갖고 있으므로 이걸 빼먹으면 첫 실측치부터 틀린다.
- **M1 fixture 3건**: 합성 데이터보다 베이스라인 실파일을 쓰는 게 스키마 구멍을
  잘 드러낸다. 길이가 다른 3개 — `p_intro_01`(27.5s) / `p_narr_04`(67.5s) /
  `p_rp_09`(139s) 조합을 권한다.
- **M2 유창성**: 베이스라인의 높은 쉼 비율(발화 27.8%)이 `pause_rate`·`mlr_sec`에
  어떻게 잡히는지가 첫 검증 지점.
- **M4 과제 생성기**: `configs/prompts/baseline_v0.yaml` 10문항을 전반부로 재사용.
- **M6 S&I**: 코퍼스가 이미 로컬에 있으므로 대기 없이 착수 가능.
  SANDI conda 환경 생성이 선행될 수 있다.
- **after 세션**: `scripts/record_baseline.ps1`을 같은 마이크·같은 거리(10cm)·
  같은 설정으로 재실행. 조건이 다르면 delta를 신뢰할 수 없다.

---

## 7. CLAUDE.md 결정 로그(§10)에 추가 제안

이 문서는 SSOT를 건드리지 않았다. 아래는 사용자가 검토 후 §10에 직접 추가할 항목.
(**주의: 현재 `~/speech-assess/CLAUDE.md`를 vim이 열고 있다 — PID 497451.
편집 전에 닫을 것.** `.CLAUDE.md.swp`도 그 뒤 정리.)

| 날짜 | 결정 | 근거 |
|---|---|---|
| 2026-09-04 | 베이스라인 캡처 = AKG USB-C 유선 인라인 마이크, 48 kHz mono 16-bit | BT HFP는 대역폭 8~16 kHz로 잘려 F0·강도 분석 불가 |
| 2026-09-04 | IR 생성기는 frames 계산 전 DC 오프셋 제거 의무 | 캡처 체인이 +114 LSB DC를 얹음. 미제거 시 노이즈 플로어 15 dB 과대평가 |
| 2026-09-04 | 실행 환경 = WSL2 Ubuntu 26.04, python 3.11 전용 venv | conda base가 3.14로 ASR 스택 미지원. SANDI 환경과 분리 |
| 2026-09-04 | S&I 라이선스 신청 항목 폐기 | 코퍼스가 이미 로컬 확보됨 (~/sandi_workspace, 46 GB) |

§6의 "32GB DDR5"도 WSL 기준 15 GB임을 각주로 달아두면 좋다.

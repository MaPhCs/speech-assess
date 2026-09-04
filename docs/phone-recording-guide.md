# 휴대폰 베이스라인 녹음 가이드

`docs/baseline-recording-protocol.md`의 휴대폰 버전. 문항 세트는 동일한
`configs/prompts/baseline_v0.yaml` (baseline_v0, 10문항).

왜 휴대폰인가: 블루투스 헤드셋 마이크는 HFP 프로파일로만 동작해 대역폭이
8~16 kHz로 잘리고 코덱 압축이 들어간다. F0·강도 분석이 무의미해진다.
휴대폰 내장 마이크는 44.1/48 kHz로 녹음하므로 훨씬 낫다.

---

## 1. 녹음 앱 설정 (제일 중요)

### iPhone — 음성 메모

**설정 > 음성 메모 > 오디오 품질 > `무손실`**

기본값은 손실 압축(AAC)이다. 무손실로 바꾸면 ALAC(.m4a)로 저장되어
원본 파형이 그대로 보존된다. 이 설정 하나가 이 문서에서 제일 중요하다.

### Android

기종마다 다르다. 우선순위대로 시도한다.

1. 기본 녹음 앱 설정에 **파일 형식 / 녹음 품질** 항목이 있으면
   `WAV` 또는 `무손실` 또는 가장 높은 비트레이트를 고른다.
   (삼성 음성 녹음: 설정 > 녹음 파일 형식)
2. WAV 옵션이 없으면 무료 앱을 하나 설치한다.
   Play 스토어에서 "PCM recorder" / "WAV recorder"로 검색하면
   48 kHz WAV로 저장하는 앱이 여럿 있다.
3. 그것도 어려우면 기본 앱의 최고 품질(m4a/AAC 256kbps 이상)로 진행한다.
   AAC 고비트레이트도 HFP보다는 훨씬 낫다.

### 공통 — 꺼야 할 것

- **"인터뷰 모드" / "회의 모드" / "음성 향상" / "노이즈 제거"를 모두 끈다.**
  이런 모드는 여러 마이크를 섞고 노이즈 억제를 적용해서 쉼 구간과
  강도 범위를 변형시킨다. 파이프라인이 재는 것이 정확히 그것들이다.
- **비행기 모드로 전환.** 전화·알림이 녹음을 중단시키는 사고를 막는다.

---

## 2. 물리 세팅

- 휴대폰 마이크는 보통 **아래쪽 모서리**에 있다. 손으로 덮지 않는다.
- 입에서 **15~20cm**, 입 정면이 아니라 살짝 비껴서(파열음 방지).
  거치대나 책에 기대 세워두고 위치를 고정한다. 손에 들면 거리가 계속 변한다.
- 조용한 방. 창문·팬·에어컨 끄기.
- **이 거리와 위치를 기억해 둔다.** 나중에 after 를 녹음할 때 같은 조건이어야
  차이가 실력 변화인지 세팅 변화인지 구분할 수 있다.

---

## 3. 녹음 순서

**파일 11개를 순서대로** 녹음한다. 파일 하나당 녹음 하나.

| 순서 | 내용 | 길이 |
|---|---|---|
| 1 | 룸톤 — 아무 말 없이 침묵 | 5초 |
| 2~11 | 아래 문항 1~10 | 각 30~90초 |

규칙:

- **문항당 한 번. 다시 찍지 않는다.** 막히고 버벅이는 것이 기록 대상이다.
- **준비 시간 없음.** 문항을 읽고 바로 시작. 생각은 15초 이내. 대본 금지.
- 순서를 바꾸거나 건너뛰지 않는다. 난이도 오름차순으로 설계되어 있다.
- **파일을 지우지 않는다.** 실패한 것도 그대로 둔다 (나중에 알려주면 된다).
- 이름은 안 바꿔도 된다. 순서대로만 녹음하면 임포트 스크립트가 처리한다.

---

## 4. 문항

### 룸톤 (문항 아님)
5초간 아무 말도 하지 않는다. 방의 노이즈 플로어를 재는 용도.

---

### 1. `p_intro_01` — 최소 30초
> Let us start the interview. Tell me about yourself.

### 2. `p_desc_02` — 최소 45초
> Describe the place where you live in detail. What does it look like, and which room do you spend the most time in?

### 3. `p_habit_03` — 최소 45초
> Tell me what you usually do on a typical weekday, from the moment you wake up until you go to bed.

### 4. `p_narr_04` — 최소 60초
> Think about a memorable trip you took. Tell me where you went, who you went with, and what you did there.

### 5. `p_narr_05` — 최소 60초
> Tell me about a problem you had while traveling and how you solved it. What exactly happened, and how did the situation turn out in the end?

### 6. `p_compare_06` — 최소 60초
> How has the way you spend your free time changed over the past five years? Compare what you used to do then with what you do now.

### 7. `p_future_07` — 최소 45초
> Tell me about something you are planning to do in the next year. What are your plans, and how are you preparing for it?

### 8. `p_rp_08` — 최소 40초
> I am going to give you a situation and ask you to act it out. You want to sign up for a class at a community center. Call them and ask three or four questions to get the information you need.

### 9. `p_rp_09` — 최소 60초
> I am sorry, but there is a problem I need you to resolve. The class you signed up for has been canceled at the last minute. Call the center, explain the situation, and propose two or three alternatives.

### 10. `p_opinion_10` — 최소 60초
> Many people say that remote work has changed the way colleagues build relationships with each other. What is your opinion on this? Explain your view and give reasons to support it.

10번은 의도적으로 수준 위(AL)다. 무너지는 것이 정상이고, 무너지는 *방식*이
before 데이터에서 가장 값진 신호다. 못하겠어도 끝까지 말한다.

---

## 5. PC로 옮기기

**절대 카카오톡·메신저로 보내지 않는다.** 메신저는 오디오를 재인코딩해서
저비트레이트로 압축한다. 여기까지 신경 쓴 것이 전부 무의미해진다.

안전한 방법:

- **USB 케이블** (가장 확실)
- **Google Drive / OneDrive / iCloud** 업로드 후 PC에서 다운로드
- **이메일 첨부** (용량 허용 범위 내에서)
- iPhone은 AirDrop → Mac, 또는 음성 메모에서 "파일에 저장" 후 iCloud Drive

옮긴 폴더를 WSL 안으로 넣고 임포트한다:

```bash
bash ~/speech-assess/scripts/import_phone_recordings.sh \
     /mnt/c/Users/math-RA304-01/Downloads/<폰에서옮긴폴더>
```

스크립트가 하는 일:

1. 오디오 파일을 **수정 시각 순으로 정렬** → 룸톤 + 문항 1~10에 매핑
2. 매핑표를 보여주고 확인을 받는다 (여기서 순서가 맞는지 눈으로 검증)
3. 원본을 `original/`에 그대로 보관 (아카이브 마스터)
4. 48 kHz mono 16-bit WAV로 변환해 표준 파일명으로 저장
5. `check_baseline.sh`를 자동 실행해 길이·클리핑·SNR 검수

---

## 6. 알아둘 한계

휴대폰 녹음은 기기 내부의 노이즈 억제·AGC를 완전히 끌 수 없다.
그래서 **S&I 코퍼스로 만든 앵커와 절대 점수를 직접 비교하면 편향이 있을 수 있다.**

다만 before/after 비교에는 문제가 없다. 중요한 것은 **같은 조건**이다:

- after 녹음도 **같은 휴대폰, 같은 앱, 같은 설정, 같은 거리**로 한다
- `session.md`에 기기·앱·설정·거리를 반드시 적는다

절대 점수보다 delta 가 신뢰할 수 있는 값이라는 점을 리포트 해석 시 감안한다.

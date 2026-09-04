#!/usr/bin/env bash
# record_baseline.sh - 베이스라인 "before" 녹음 (macOS / Linux)
# Windows 는 record_baseline.ps1 을 쓰세요.
#
#   macOS : brew install ffmpeg   /  Linux : sudo apt install ffmpeg
#   실행  : bash record_baseline.sh
#   원칙  : 문항당 한 번. 재녹음하지 않습니다.
set -u
MAXSEC=180
OUT="baseline_$(date +%F)"

command -v ffmpeg >/dev/null || { echo "ffmpeg 가 필요합니다."; exit 1; }
case "$(uname -s)" in
  Darwin) FMT=avfoundation
          echo "=== 입력 장치 ==="; ffmpeg -hide_banner -f avfoundation -list_devices true -i "" 2>&1 | sed -n '/AVFoundation audio/,$p'
          read -rp "오디오 장치 번호: " DEV; IN=":$DEV" ;;
  *)      FMT=alsa
          echo "=== 입력 장치 ==="; arecord -l 2>/dev/null || echo "(arecord 없음)"
          read -rp "ALSA 장치 [기본 default]: " DEV; IN="${DEV:-default}" ;;
esac
mkdir -p "$OUT"

ids=(p_intro_01 p_desc_02 p_habit_03 p_narr_04 p_narr_05 p_compare_06 p_future_07 p_rp_08 p_rp_09 p_opinion_10)
mins=(30 45 45 60 60 60 45 40 60 60)
texts=(
"Let us start the interview. Tell me about yourself."
"Describe the place where you live in detail. What does it look like, and which room do you spend the most time in?"
"Tell me what you usually do on a typical weekday, from the moment you wake up until you go to bed."
"Think about a memorable trip you took. Tell me where you went, who you went with, and what you did there."
"Tell me about a problem you had while traveling and how you solved it. What exactly happened, and how did the situation turn out in the end?"
"How has the way you spend your free time changed over the past five years? Compare what you used to do then with what you do now."
"Tell me about something you are planning to do in the next year. What are your plans, and how are you preparing for it?"
"I am going to give you a situation and ask you to act it out. You want to sign up for a class at a community center. Call them and ask three or four questions to get the information you need."
"I am sorry, but there is a problem I need you to resolve. The class you signed up for has been canceled at the last minute. Call the center, explain the situation, and propose two or three alternatives."
"Many people say that remote work has changed the way colleagues build relationships with each other. What is your opinion on this? Explain your view and give reasons to support it."
)

rec () { ffmpeg -hide_banner -loglevel warning -f "$FMT" -i "$IN" -ac 1 -ar 48000 -c:a pcm_s16le -t "$2" "$1"; }
rep () {
  local d p m o
  o=$(ffmpeg -hide_banner -i "$1" -af volumedetect -f null - 2>&1)
  d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$1")
  p=$(sed -n 's/.*max_volume: \(-*[0-9.]*\) dB.*/\1/p' <<<"$o" | head -1)
  m=$(sed -n 's/.*mean_volume: \(-*[0-9.]*\) dB.*/\1/p' <<<"$o" | head -1)
  printf "%.1f %s %s" "$d" "$p" "$m"
}

if [ ! -f "$OUT/roomtone.wav" ]; then
  echo; echo "[0/10] 룸톤 5초. 아무 말도 하지 말고 조용히 계세요."
  read -rp "준비되면 Enter"
  rec "$OUT/roomtone.wav" 5
  echo "  노이즈 플로어: $(rep "$OUT/roomtone.wav")  (dur peak mean)"
fi

for i in "${!ids[@]}"; do
  id=${ids[$i]}; wav="$OUT/$id.wav"
  if [ -f "$wav" ]; then echo "[$((i+1))/10] $id 이미 있음 - 건너뜀"; continue; fi
  echo; printf '=%.0s' {1..78}; echo
  echo "[$((i+1))/10]  $id   (최소 ${mins[$i]}초)"
  printf '=%.0s' {1..78}; echo; echo
  echo "${texts[$i]}"; echo
  echo "Enter -> 3초 뒤 시작. 말이 끝나면 q + Enter."
  read -rp "준비"
  for c in 3 2 1; do printf "%s... " $c; sleep 1; done; echo "녹음 중 (q + Enter 로 종료)"
  rec "$wav" "$MAXSEC"
  read -r d p m <<<"$(rep "$wav")"
  echo "  -> ${d}s, peak ${p} dB, mean ${m} dB"
  awk -v d="$d" -v mn="${mins[$i]}" 'BEGIN{if(d<mn) print "  ! 길이 " d "s < 목표 " mn "s"; if(d<20) print "  ! 20초 미만 - 유효성 게이트 FAIL 예상"}'
  awk -v p="$p" 'BEGIN{if(p>=-1) print "  ! 클리핑. 입력 게인을 낮추세요"; if(p<-30) print "  ! 너무 작음. 입력 게인을 올리세요"}'
done

[ -f "$OUT/session.md" ] || cat > "$OUT/session.md" <<NOTE
# 베이스라인 세션 기록

- 날짜: $(date '+%F %H:%M')
- 세트: baseline_v0 (10문항)
- 입력 장치: $FMT $IN
- 포맷: WAV / mono / 48000 Hz / 16-bit PCM

## 직접 채워주세요
- 마이크 종류/모델:
- 입 - 마이크 거리(cm):
- 방/환경:
- OS 마이크 향상 기능을 껐는지 (노이즈 억제 / AGC / 에코 제거):
- 몸 상태:
- 주관적 소감 (어느 문항에서 막혔는지):
NOTE

echo; echo "완료: $OUT"

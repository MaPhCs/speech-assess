#!/usr/bin/env bash
# import_phone_recordings.sh - 휴대폰으로 녹음한 베이스라인을 프로젝트로 들여온다.
#
#   사용: bash scripts/import_phone_recordings.sh <폰에서옮긴폴더> [출력폴더]
#
# 전제: 룸톤 1개 + 문항 10개를 순서대로 녹음했고, 파일을 지우지 않았다.
#       파일명은 아무래도 상관없다. 수정 시각 순서로 매핑한다.
#
# 하는 일:
#   1) 오디오 파일을 수정 시각 순으로 정렬해 roomtone + p_* 에 매핑
#   2) 매핑표를 보여주고 확인을 받는다
#   3) 원본을 original/ 에 보관 (아카이브 마스터, 손대지 않음)
#   4) 48 kHz mono 16-bit WAV 로 변환해 표준 파일명으로 저장
#   5) check_baseline.sh 로 검수
set -euo pipefail

SRC="${1:?사용법: import_phone_recordings.sh <소스폴더> [출력폴더]}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname "$HERE")"
DST="${2:-$ROOT/data/baseline/baseline_$(date +%F)}"

command -v ffmpeg  >/dev/null || { echo "ffmpeg 가 필요합니다: sudo apt install ffmpeg"; exit 1; }
command -v ffprobe >/dev/null || { echo "ffprobe 가 필요합니다: sudo apt install ffmpeg"; exit 1; }
[ -d "$SRC" ] || { echo "소스 폴더가 없습니다: $SRC"; exit 1; }

IDS=(roomtone p_intro_01 p_desc_02 p_habit_03 p_narr_04 p_narr_05 \
     p_compare_06 p_future_07 p_rp_08 p_rp_09 p_opinion_10)

# --- 오디오 파일 수집 (수정 시각 오름차순) ---
mapfile -t FILES < <(
  find "$SRC" -maxdepth 2 -type f \
       \( -iname '*.m4a' -o -iname '*.wav' -o -iname '*.mp3' -o -iname '*.aac' \
          -o -iname '*.flac' -o -iname '*.ogg' -o -iname '*.opus' -o -iname '*.amr' \
          -o -iname '*.3gp' -o -iname '*.caf' -o -iname '*.aiff' \) \
       -printf '%T@\t%p\n' | sort -n | cut -f2-
)

N=${#FILES[@]}
if [ "$N" -eq 0 ]; then
  echo "오디오 파일을 찾지 못했습니다: $SRC"
  exit 1
fi

echo "발견한 오디오 파일: $N 개  (수정 시각 순)"
echo

# --- 매핑표 미리보기 ---
printf "%-4s %-14s %8s  %s\n" "#" "->  ID" "길이" "원본 파일"
printf -- "--------------------------------------------------------------------------\n"
for i in "${!FILES[@]}"; do
  f="${FILES[$i]}"
  dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f" 2>/dev/null || echo 0)
  id="(초과 - 무시됨)"
  [ "$i" -lt "${#IDS[@]}" ] && id="${IDS[$i]}"
  printf "%-4s %-14s %7.1fs  %s\n" "$((i+1))" "$id" "$dur" "$(basename "$f")"
done
echo

if [ "$N" -lt "${#IDS[@]}" ]; then
  echo "! 파일이 ${#IDS[@]} 개보다 적습니다. 부족한 항목은 건너뜁니다."
  echo "  (룸톤을 안 찍었다면 순서가 통째로 밀립니다. 위 표를 꼭 확인하세요.)"
  echo
fi

echo "위 매핑이 맞습니까? 길이를 보고 판단하세요:"
echo "  - 1번은 룸톤이라 5초 내외여야 합니다"
echo "  - 나머지는 30초 이상이어야 합니다"
read -rp "진행하려면 yes 를 입력: " ans
[ "$ans" = "yes" ] || { echo "중단했습니다."; exit 1; }

# --- 복사 + 변환 ---
mkdir -p "$DST/original"
echo
for i in "${!IDS[@]}"; do
  [ "$i" -lt "$N" ] || break
  src="${FILES[$i]}"
  id="${IDS[$i]}"
  ext="${src##*.}"

  cp -n "$src" "$DST/original/${id}.${ext}"

  # 48 kHz mono 16-bit PCM 로 정규화. 리샘플만 하고 음량은 건드리지 않는다
  # (정규화나 필터를 걸면 intensity_db 와 클리핑 판정이 오염된다).
  ffmpeg -hide_banner -loglevel error -y \
         -i "$src" -ac 1 -ar 48000 -c:a pcm_s16le "$DST/${id}.wav"
  printf "  %-14s <- %s\n" "${id}.wav" "$(basename "$src")"
done

# --- 세션 메모 뼈대 ---
if [ ! -f "$DST/session.md" ]; then
  cat > "$DST/session.md" <<NOTE
# baseline session log

- date: $(date '+%F %H:%M')
- set: baseline_v0 (10 prompts)
- capture: 휴대폰 녹음 (import_phone_recordings.sh 로 임포트)
- format: 원본은 original/ 에 보관, 작업본은 WAV / mono / 48000 Hz / 16-bit PCM

## 직접 채워주세요 (after 와 비교하려면 반드시 필요합니다)

- 휴대폰 기종:
- 녹음 앱 이름:
- 앱의 품질/포맷 설정 (예: 음성 메모 무손실 / WAV 48kHz):
- 입 - 휴대폰 거리(cm), 거치 방법:
- 방/환경, 배경 소음원:
- 음성 향상 / 노이즈 제거 / 인터뷰 모드를 껐는지:
- 몸 상태 (감기, 피로 등):
- 주관적 소감 (어느 문항에서 막혔는지, 무엇이 어려웠는지):
NOTE
  echo
  echo "session.md 뼈대를 만들었습니다. 빈 항목을 채워주세요."
fi

echo
echo "임포트 완료: $DST"
echo
echo "=============================== 검수 ==============================="
bash "$HERE/check_baseline.sh" "$DST" || true

#!/usr/bin/env python3
"""baseline 녹음 검수. ffmpeg 불필요 (numpy만 있으면 됨).

    python3 scripts/check_baseline.py data/baseline/baseline_2026-09-04

IR-spec v1.0 audio 블록의 duration_sec / sr / snr_db / clipping_ratio 를
그대로 계산한다. 유효성 게이트(채점 체인 1)가 무엇을 볼지 미리 알 수 있다.

측정 주의 두 가지:
  - DC 오프셋을 먼저 제거한다. 값싼 ADC 는 수백 LSB 의 DC 를 얹는데,
    그대로 두면 무음 구간 RMS 가 DC 로 채워져 노이즈 플로어가 15 dB 이상
    과대평가되고 SNR 이 실제보다 훨씬 낮게 나온다.
  - SNR 은 파일 전체 RMS 가 아니라 발화 프레임과 무음 프레임을 분리해서
    계산한다. 전체 RMS 로 재면 쉼이 길수록 SNR 이 낮게 나온다.
"""
import sys, os, wave, math

try:
    import numpy as np
except ImportError:
    sys.exit("numpy 가 필요합니다:  python3 -m pip install numpy")

IDS = ["p_intro_01", "p_desc_02", "p_habit_03", "p_narr_04", "p_narr_05",
       "p_compare_06", "p_future_07", "p_rp_08", "p_rp_09", "p_opinion_10"]
MINS = [30, 45, 45, 60, 60, 60, 45, 40, 60, 60]

FS = 32768.0
GATE_MIN_DURATION = 20.0   # rubric validity.min_duration_sec
CLIP_THRESH = 32700
MAXSEC_CAP = 180.0         # recorder -t cap; 도달했으면 잘렸다는 뜻
VAD_MARGIN_DB = 10.0       # 노이즈 플로어 + 이만큼 넘으면 발화 프레임


def db(v):
    return float("-inf") if v <= 0 else 20 * math.log10(v / FS)


def load(path):
    with wave.open(path, "rb") as w:
        ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width != 2:
        return None, dict(err="%d-bit (16-bit 필요)" % (width * 8))
    x = np.frombuffer(raw, dtype="<i2").astype(np.float64)
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    dc = float(np.mean(x))
    clipped = int(np.count_nonzero(np.abs(x) >= CLIP_THRESH))   # DC 제거 전에 판정
    return x - dc, dict(ch=ch, sr=sr, n=len(x), dur=len(x) / float(sr),
                        dc=dc, clipped=clipped, err=None)


def frame_rms(x, sr, ms=20):
    f = int(sr * ms / 1000)
    nf = len(x) // f
    if nf == 0:
        return np.array([])
    return np.sqrt(np.mean(x[:nf * f].reshape(nf, f) ** 2, axis=1))


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    d = sys.argv[1]
    if not os.path.isdir(d):
        sys.exit("폴더가 없습니다: %s" % d)

    problems, notes = [], []

    noise = None
    rt = os.path.join(d, "roomtone.wav")
    if os.path.isfile(rt):
        x, m = load(rt)
        if m["err"]:
            problems.append("roomtone.wav: " + m["err"])
        else:
            noise = float(np.median(frame_rms(x, m["sr"])))
            print("룸톤  %.1fs   노이즈 플로어 %.1f dBFS   (DC %+.1f 제거 후)"
                  % (m["dur"], db(noise), m["dc"]))
            if db(noise) > -55:
                notes.append("룸톤 노이즈 플로어 %.1f dBFS - 조용한 방 기준(-60 이하)보다 높음" % db(noise))
    else:
        problems.append("roomtone.wav 없음 - SNR 기준선을 잡을 수 없습니다")

    print()
    hdr = ("%-14s %8s %6s %3s %8s %8s %7s %8s %8s   %s"
           % ("ID", "DUR", "SR", "CH", "PEAK", "발화RMS", "SNR", "발화%", "CLIP%", "판정"))
    print(hdr)
    print("-" * len(hdr))

    usable = 0
    for i, pid in enumerate(IDS):
        f = os.path.join(d, pid + ".wav")
        if not os.path.isfile(f):
            print("%-14s %s" % (pid, "파일 없음"))
            problems.append("%s: 파일 없음" % pid)
            continue
        x, m = load(f)
        if m["err"]:
            print("%-14s %s" % (pid, m["err"]))
            problems.append("%s: %s" % (pid, m["err"]))
            continue

        fr = frame_rms(x, m["sr"])
        peak_db = db(float(np.max(np.abs(x)))) if x.size else float("-inf")
        if noise:
            thr = noise * (10 ** (VAD_MARGIN_DB / 20.0))
            sp, si = fr[fr >= thr], fr[fr < thr]
            sp_db = db(float(np.sqrt(np.mean(sp ** 2)))) if sp.size else float("-inf")
            si_db = db(float(np.median(si))) if si.size else float("-inf")
            snr = sp_db - si_db if (sp.size and si.size) else float("nan")
            act = 100.0 * sp.size / max(fr.size, 1)
        else:
            sp_db = snr = act = float("nan")

        clip_pct = 100.0 * m["clipped"] / max(m["n"], 1)

        bad, warn = [], []
        if m["sr"] < 16000:               bad.append("SR낮음")
        if m["ch"] != 1:                  bad.append("모노아님")
        if m["dur"] < GATE_MIN_DURATION:  bad.append("20초미만")
        if clip_pct > 0.01:               bad.append("클리핑")
        if GATE_MIN_DURATION <= m["dur"] < MINS[i]: warn.append("목표미달")
        if m["dur"] >= MAXSEC_CAP - 0.5:  warn.append("180초잘림")
        if peak_db < -30:                 warn.append("레벨낮음")
        if snr == snr and snr < 15:       warn.append("SNR낮음")
        if abs(m["dc"]) > 50:             warn.append("DC오프셋")

        verdict = "OK" if not (bad or warn) else " ".join(bad + warn)
        if not bad:
            usable += 1
        problems.extend("%s: %s" % (pid, b) for b in bad)
        notes.extend("%s: %s" % (pid, w) for w in warn)

        print("%-14s %7.1fs %6d %3d %8.1f %8.1f %7.1f %7.1f%% %7.3f%%   %s"
              % (pid, m["dur"], m["sr"], m["ch"], peak_db, sp_db, snr, act, clip_pct, verdict))

    print()
    print("사용 가능: %d/%d" % (usable, len(IDS)))
    if problems:
        print("\n[치명] 데이터를 쓸 수 없음 - 재녹음 검토")
        for p in problems:
            print("  -", p)
    if notes:
        print("\n[참고] 사용 가능 - session.md 에 기록만")
        for n in notes:
            print("  -", n)
    if not problems:
        print("\n치명적 문제 없음. 동결하세요:  chmod -R a-w %s" % d)


if __name__ == "__main__":
    main()

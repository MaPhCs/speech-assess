<#
  record_baseline.ps1 - baseline "before" recording for speech-assess

  Pure ASCII on purpose: Windows PowerShell 5.1 reads BOM-less files as ANSI,
  so any non-ASCII character in here becomes mojibake and breaks the parser.
  The Korean documentation lives in docs/baseline-recording-protocol.md.

  Setup (once):
      winget install Gyan.FFmpeg
      # open a NEW PowerShell window afterwards so PATH picks it up

  Run:
      .\record_baseline.ps1
      .\record_baseline.ps1 -ListOnly
      .\record_baseline.ps1 -Mic "@device_cm_{...}\wave_{...}"

  If execution policy blocks it:
      Unblock-File .\record_baseline.ps1
      powershell -NoProfile -ExecutionPolicy Bypass -File .\record_baseline.ps1
  If a group policy still blocks it, use record_baseline.bat instead.

  Rule: ONE take per prompt. Do not re-record.
#>
param(
    [string]$Mic,
    [switch]$ListOnly,
    # 180 was too tight: the first baseline session hit the cap on a prompt and
    # truncated the answer mid-sentence. 300 leaves headroom; nobody talks that
    # long, and the file is stopped with q anyway.
    [int]$MaxSec = 300
)

# NOT "Stop": ffmpeg writes everything to stderr, and Windows PowerShell 5.1
# wraps redirected native stderr in ErrorRecords (NativeCommandError). With
# Stop that turns ffmpeg's normal banner into a terminating error.
$ErrorActionPreference = "Continue"

# ffmpeg emits UTF-8. Without this, a non-ASCII device name (e.g. a Korean
# Bluetooth headset) decodes as CP949 and comes back as mojibake.
$prevOutEnc = [Console]::OutputEncoding
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

$OutDir = Join-Path (Get-Location) ("baseline_" + (Get-Date -Format "yyyy-MM-dd"))

$PROMPTS = @(
 @{id="p_intro_01";   min=30; text="Let us start the interview. Tell me about yourself."}
 @{id="p_desc_02";    min=45; text="Describe the place where you live in detail. What does it look like, and which room do you spend the most time in?"}
 @{id="p_habit_03";   min=45; text="Tell me what you usually do on a typical weekday, from the moment you wake up until you go to bed."}
 @{id="p_narr_04";    min=60; text="Think about a memorable trip you took. Tell me where you went, who you went with, and what you did there."}
 @{id="p_narr_05";    min=60; text="Tell me about a problem you had while traveling and how you solved it. What exactly happened, and how did the situation turn out in the end?"}
 @{id="p_compare_06"; min=60; text="How has the way you spend your free time changed over the past five years? Compare what you used to do then with what you do now."}
 @{id="p_future_07";  min=45; text="Tell me about something you are planning to do in the next year. What are your plans, and how are you preparing for it?"}
 @{id="p_rp_08";      min=40; text="I am going to give you a situation and ask you to act it out. You want to sign up for a class at a community center. Call them and ask three or four questions to get the information you need."}
 @{id="p_rp_09";      min=60; text="I am sorry, but there is a problem I need you to resolve. The class you signed up for has been canceled at the last minute. Call the center, explain the situation, and propose two or three alternatives."}
 @{id="p_opinion_10"; min=60; text="Many people say that remote work has changed the way colleagues build relationships with each other. What is your opinion on this? Explain your view and give reasons to support it."}
)

function Cleanup {
    try { [Console]::OutputEncoding = $prevOutEnc } catch { }
}

foreach ($exe in @("ffmpeg","ffprobe")) {
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) {
        Write-Host ""
        Write-Host ("  " + $exe + " not found.") -ForegroundColor Red
        Write-Host "  Run:  winget install Gyan.FFmpeg" -ForegroundColor Yellow
        Write-Host "  Then open a NEW PowerShell window and try again." -ForegroundColor Yellow
        Cleanup; exit 1
    }
}

# Run a native command through cmd.exe so that stderr is merged at the OS
# level. Doing the merge in PowerShell 5.1 ("2>&1" here) would turn every
# ffmpeg stderr line into a NativeCommandError.
function Invoke-Capture([string]$cmdline) {
    return ((& $env:ComSpec /c "$cmdline 2>&1") | Out-String)
}

function Get-RawDeviceList {
    return (Invoke-Capture "ffmpeg -hide_banner -list_devices true -f dshow -i dummy")
}

# Returns objects with Name (human readable, may be non-ASCII) and Alt (the
# "@device_cm_{GUID}\wave_{GUID}" alternative name, always ASCII).
# Prefer Alt when talking to ffmpeg: a non-ASCII Name does not survive the
# round trip through the console encoding and dshow then cannot find it.
function Get-AudioDevices {
    $lines = (Get-RawDeviceList) -split "[\r\n]+"
    # A plain array on purpose: in Windows PowerShell 5.1, wrapping a
    # System.Collections.Generic.List in @() throws "Argument types do not match".
    $devs = @()
    $pending = $null
    $section = "audio"   # form B uses section headers; form A tags each line

    foreach ($ln in $lines) {
        if ($ln -match "DirectShow video devices") { $section = "video"; $pending = $null; continue }
        if ($ln -match "DirectShow audio devices") { $section = "audio"; $pending = $null; continue }

        if ($ln -match 'Alternative name\s+"([^"]+)"') {
            if ($null -ne $pending) {
                $devs += [pscustomobject]@{ Name = $pending; Alt = $Matches[1] }
                $pending = $null
            }
            continue
        }
        if ($ln -match '"([^"]+)"\s*\(audio\)') {
            if ($null -ne $pending) { $devs += [pscustomobject]@{ Name = $pending; Alt = $null } }
            $pending = $Matches[1]; continue
        }
        if ($ln -match '"([^"]+)"\s*\(video\)') {
            if ($null -ne $pending) { $devs += [pscustomobject]@{ Name = $pending; Alt = $null } }
            $pending = $null; continue
        }
        if ($ln -match '"([^"]+)"') {
            if ($null -ne $pending) { $devs += [pscustomobject]@{ Name = $pending; Alt = $null } }
            if ($section -eq "audio") { $pending = $Matches[1] } else { $pending = $null }
        }
    }
    if ($null -ne $pending) { $devs += [pscustomobject]@{ Name = $pending; Alt = $null } }
    # plain return: every caller wraps in @(), so do not add a comma wrapper
    # (that would nest the array and collapse N devices into one element)
    return $devs
}

$MicLabel = $Mic
if ($ListOnly -or -not $Mic) {
    Write-Host ""
    Write-Host "=== INPUT DEVICES ===" -ForegroundColor Cyan
    $devs = @(Get-AudioDevices)
    if ($devs.Count -eq 0) {
        Write-Host "Could not parse the device list. Raw ffmpeg output follows:" -ForegroundColor Yellow
        Write-Host (Get-RawDeviceList)
        Write-Host "Pass the device name directly, for example:" -ForegroundColor Yellow
        Write-Host "  .\record_baseline.ps1 -Mic ""@device_cm_{GUID}\wave_{GUID}""" -ForegroundColor Yellow
        Cleanup; exit 1
    }
    for ($i = 0; $i -lt $devs.Count; $i++) {
        Write-Host ("  [{0}] {1}" -f $i, $devs[$i].Name)
        if ($devs[$i].Alt) { Write-Host ("      id: " + $devs[$i].Alt) -ForegroundColor DarkGray }
        else { Write-Host "      id: (no alternative name - a non-ASCII device name may fail)" -ForegroundColor DarkYellow }
    }
    if ($ListOnly) { Cleanup; exit 0 }
    Write-Host ""
    $sel = Read-Host "Microphone number"
    $idx = 0
    if (-not [int]::TryParse($sel, [ref]$idx) -or $idx -lt 0 -or $idx -ge $devs.Count) {
        Write-Host "Invalid selection." -ForegroundColor Red
        Cleanup; exit 1
    }
    $MicLabel = $devs[$idx].Name
    if ($devs[$idx].Alt) { $Mic = $devs[$idx].Alt } else { $Mic = $devs[$idx].Name }
}
Write-Host ("Using microphone: " + $MicLabel) -ForegroundColor Green
Write-Host ("  device id: " + $Mic) -ForegroundColor DarkGray

function Record-One($path, $cap) {
    & ffmpeg -hide_banner -loglevel warning -f dshow -i "audio=$Mic" -ac 1 -ar 48000 -c:a pcm_s16le -t $cap "$path"
}

function Report-One($path) {
    $o = Invoke-Capture ('ffmpeg -hide_banner -i "' + $path + '" -af volumedetect -f null -')
    $dur = 0.0
    $d = (& $env:ComSpec /c ('ffprobe -v error -show_entries format=duration -of csv=p=0 "' + $path + '" 2>nul')) | Select-Object -First 1
    if ($d -match "^\s*([\d.]+)") { $dur = [double]$Matches[1] }
    $peak = $null
    $mean = $null
    if ($o -match "max_volume:\s*(-?[\d.]+) dB")  { $peak = [double]$Matches[1] }
    if ($o -match "mean_volume:\s*(-?[\d.]+) dB") { $mean = [double]$Matches[1] }
    return [pscustomobject]@{ dur = [math]::Round($dur,1); peak = $peak; mean = $mean }
}

function Fmt($v) { if ($null -eq $v) { return "n/a" } else { return $v } }

# A file that exists but is tiny means ffmpeg failed; treat it as absent.
function Test-Recorded($path) {
    if (-not (Test-Path $path)) { return $false }
    return ((Get-Item $path).Length -gt 2048)
}

# --- microphone smoke test: fail loudly here, not ten prompts later ---
Write-Host ""
Write-Host "Testing the microphone (1 second)..." -ForegroundColor Cyan
$probe = Join-Path ([IO.Path]::GetTempPath()) ("mictest_" + [Guid]::NewGuid().ToString("N") + ".wav")
Record-One $probe 1
if (-not (Test-Recorded $probe)) {
    Write-Host ""
    Write-Host "  Microphone test FAILED - ffmpeg could not open the device." -ForegroundColor Red
    Write-Host "  Things to check:" -ForegroundColor Yellow
    Write-Host "    - is the headset connected and set as the input device?" -ForegroundColor Yellow
    Write-Host "    - Settings > Privacy & security > Microphone: allow desktop apps" -ForegroundColor Yellow
    Write-Host "    - is another app holding the mic exclusively?" -ForegroundColor Yellow
    Write-Host "    - Bluetooth headsets expose a mic only in hands-free mode" -ForegroundColor Yellow
    Write-Host "  Run  .\record_baseline.ps1 -ListOnly  and try another device." -ForegroundColor Yellow
    Remove-Item $probe -ErrorAction SilentlyContinue
    Cleanup; exit 1
}
$pr = Report-One $probe
Remove-Item $probe -ErrorAction SilentlyContinue
Write-Host ("  OK - captured {0}s, peak {1} dB" -f $pr.dur, (Fmt $pr.peak)) -ForegroundColor Green

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

# --- room tone: the noise-floor reference used for snr_db later ---
$rt = Join-Path $OutDir "roomtone.wav"
if (-not (Test-Recorded $rt)) {
    Write-Host ""
    Write-Host "[0/10] ROOM TONE - 5 seconds of silence. Say nothing." -ForegroundColor Cyan
    Read-Host "Press Enter when ready"
    Record-One $rt 5
    $r = Report-One $rt
    Write-Host ("  noise floor: mean {0} dB / peak {1} dB" -f (Fmt $r.mean), (Fmt $r.peak)) -ForegroundColor DarkGray
    if ($null -ne $r.mean -and $r.mean -gt -50) {
        Write-Host "  [!] background noise is high - check fan / AC / windows" -ForegroundColor Yellow
    }
}

$n = 0
foreach ($p in $PROMPTS) {
    $n++
    $wav = Join-Path $OutDir ($p.id + ".wav")
    if (Test-Recorded $wav) {
        Write-Host ("[{0}/10] {1} already exists - skipping (re-recording contaminates the baseline)" -f $n, $p.id) -ForegroundColor DarkGray
        continue
    }
    if (Test-Path $wav) { Remove-Item $wav -ErrorAction SilentlyContinue }

    Write-Host ""
    Write-Host ("-" * 78) -ForegroundColor Cyan
    Write-Host ("[{0}/10]  {1}   (target: at least {2} seconds)" -f $n, $p.id, $p.min) -ForegroundColor Cyan
    Write-Host ("-" * 78) -ForegroundColor Cyan
    Write-Host ""
    Write-Host ("  " + $p.text) -ForegroundColor White
    Write-Host ""
    Write-Host "  Press Enter (nothing else) to start a 3 second countdown, then speak." -ForegroundColor DarkGray
    Write-Host "  When you have finished answering, press  q  and then Enter." -ForegroundColor DarkGray
    Read-Host "Ready"
    foreach ($c in 3,2,1) {
        Write-Host ("  " + $c + "...") -ForegroundColor Yellow
        Start-Sleep -Seconds 1
    }
    Write-Host "  RECORDING - press q then Enter when you finish" -ForegroundColor Green

    Record-One $wav $MaxSec

    if (-not (Test-Recorded $wav)) {
        Write-Host ""
        Write-Host "  Recording FAILED - the device stopped working mid-session." -ForegroundColor Red
        Write-Host ("  Stopping here so the rest of the set is not wasted. Completed: " + ($n - 1) + "/10.") -ForegroundColor Yellow
        Write-Host "  Fix the device, then re-run - finished prompts are skipped automatically." -ForegroundColor Yellow
        if (Test-Path $wav) { Remove-Item $wav -ErrorAction SilentlyContinue }
        Cleanup; exit 1
    }

    $r = Report-One $wav
    $warn = @()
    if ($r.dur -lt 20) {
        $warn += ("duration {0}s is under 20s - validity gate will FAIL" -f $r.dur)
    }
    elseif ($r.dur -lt $p.min) {
        $warn += ("duration {0}s is short of the {1}s target" -f $r.dur, $p.min)
    }
    if ($null -ne $r.peak -and $r.peak -ge -1.0) {
        $warn += ("peak {0} dB - CLIPPING, lower the input gain" -f $r.peak)
    }
    if ($null -ne $r.peak -and $r.peak -lt -30.0) {
        $warn += ("peak {0} dB - too quiet, raise the input gain" -f $r.peak)
    }
    $col = "Green"
    if ($warn.Count -gt 0) { $col = "Yellow" }
    Write-Host ("  -> {0}s, peak {1} dB, mean {2} dB" -f $r.dur, (Fmt $r.peak), (Fmt $r.mean)) -ForegroundColor $col
    foreach ($w in $warn) { Write-Host ("  [!] " + $w) -ForegroundColor Yellow }
    if ($warn.Count -gt 0) {
        Write-Host "  (fix the gain before the NEXT prompt - do not re-record this one)" -ForegroundColor DarkGray
    }
}

$note = Join-Path $OutDir "session.md"
if (-not (Test-Path $note)) {
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm"
    $lines = @(
        "# baseline session log",
        "",
        # parentheses are required: in an array literal the comma binds tighter
        # than +, so "a: " + $v, "next" parses as "a: " + ($v, "next") and the
        # field ends up split across two lines.
        ("- date: " + $stamp),
        "- set: baseline_v0 (10 prompts)",
        ("- mic device: " + $MicLabel),
        ("- device id: " + $Mic),
        "- format: WAV / mono / 48000 Hz / 16-bit PCM",
        "",
        "## fill these in yourself",
        "",
        "- mic model:",
        "- mouth-to-mic distance (cm):",
        "- room / background noise:",
        "- mic enhancements disabled? (noise suppression / AGC / echo cancel):",
        "- physical condition (cold, tired, etc):",
        "- subjective notes (which prompts you got stuck on, what was hard):"
    )
    $lines | Out-File -FilePath $note -Encoding utf8
}

Write-Host ""
Write-Host ("DONE. Saved to: " + $OutDir) -ForegroundColor Green
Write-Host "Fill in the blanks in session.md, then transfer the whole folder." -ForegroundColor Cyan
Cleanup

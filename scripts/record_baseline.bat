@echo off
setlocal EnableExtensions
title speech-assess baseline recording
REM ============================================================
REM  record_baseline.bat - baseline "before" recording
REM  Batch version. NOT affected by PowerShell execution policy.
REM  Use this if record_baseline.ps1 is blocked.
REM
REM  Setup (once):  winget install Gyan.FFmpeg   (then open a NEW window)
REM  Run        :  double-click, or  record_baseline.bat
REM
REM  Rule: ONE take per prompt. Do not re-record.
REM ============================================================

where ffmpeg >nul 2>&1
if errorlevel 1 (
  echo.
  echo   ffmpeg not found.
  echo   Run:  winget install Gyan.FFmpeg
  echo   Then open a NEW console window and try again.
  echo.
  pause
  exit /b 1
)

set "OUT=baseline_recordings"
if not exist "%OUT%" mkdir "%OUT%"

echo.
echo ============================================================
echo   INPUT DEVICES
echo ============================================================
ffmpeg -hide_banner -list_devices true -f dshow -i dummy 2>&1 | findstr /C:"\"" | findstr /V /C:"Alternative name"
echo.
echo Copy the microphone name EXACTLY as shown above, without quotes.
set "MIC="
set /p "MIC=Microphone name: "
if not defined MIC ( echo No device given. & pause & exit /b 1 )
echo Using: %MIC%

REM ---------- room tone ----------
if not exist "%OUT%\roomtone.wav" (
  echo.
  echo [0/10] ROOM TONE - 5 seconds of silence. Say nothing.
  pause
  ffmpeg -hide_banner -loglevel warning -f dshow -i audio="%MIC%" -ac 1 -ar 48000 -c:a pcm_s16le -t 5 "%OUT%\roomtone.wav"
  call :report "%OUT%\roomtone.wav" 0 roomtone
)

call :ask 1  p_intro_01   30 "Let us start the interview. Tell me about yourself."
call :ask 2  p_desc_02    45 "Describe the place where you live in detail. What does it look like, and which room do you spend the most time in?"
call :ask 3  p_habit_03   45 "Tell me what you usually do on a typical weekday, from the moment you wake up until you go to bed."
call :ask 4  p_narr_04    60 "Think about a memorable trip you took. Tell me where you went, who you went with, and what you did there."
call :ask 5  p_narr_05    60 "Tell me about a problem you had while traveling and how you solved it. What exactly happened, and how did the situation turn out in the end?"
call :ask 6  p_compare_06 60 "How has the way you spend your free time changed over the past five years? Compare what you used to do then with what you do now."
call :ask 7  p_future_07  45 "Tell me about something you are planning to do in the next year. What are your plans, and how are you preparing for it?"
call :ask 8  p_rp_08      40 "I am going to give you a situation and ask you to act it out. You want to sign up for a class at a community center. Call them and ask three or four questions to get the information you need."
call :ask 9  p_rp_09      60 "I am sorry, but there is a problem I need you to resolve. The class you signed up for has been canceled at the last minute. Call the center, explain the situation, and propose two or three alternatives."
call :ask 10 p_opinion_10 60 "Many people say that remote work has changed the way colleagues build relationships with each other. What is your opinion on this? Explain your view and give reasons to support it."

REM ---------- session note ----------
if not exist "%OUT%\session.md" (
  >  "%OUT%\session.md" echo # baseline session log
  >> "%OUT%\session.md" echo.
  >> "%OUT%\session.md" echo - date: %DATE% %TIME%
  >> "%OUT%\session.md" echo - set: baseline_v0 ^(10 prompts^)
  >> "%OUT%\session.md" echo - mic device: %MIC%
  >> "%OUT%\session.md" echo - format: WAV / mono / 48000 Hz / 16-bit PCM
  >> "%OUT%\session.md" echo.
  >> "%OUT%\session.md" echo ## fill these in yourself
  >> "%OUT%\session.md" echo.
  >> "%OUT%\session.md" echo - mic model:
  >> "%OUT%\session.md" echo - mouth-to-mic distance ^(cm^):
  >> "%OUT%\session.md" echo - room / background noise:
  >> "%OUT%\session.md" echo - mic enhancements disabled? ^(noise suppression / AGC / echo cancel^):
  >> "%OUT%\session.md" echo - physical condition ^(cold, tired, etc^):
  >> "%OUT%\session.md" echo - subjective notes ^(which prompts you got stuck on^):
)

echo.
echo ============================================================
echo   DONE. Saved to: %CD%\%OUT%
echo   Fill in the blanks in session.md, then transfer the folder.
echo ============================================================
pause
exit /b 0

REM ============================================================
:ask
set "N=%~1"
set "ID=%~2"
set "MIN=%~3"
set "TXT=%~4"
if exist "%OUT%\%ID%.wav" (
  echo [%N%/10] %ID% already exists - skipping. Re-recording contaminates the baseline.
  exit /b 0
)
echo.
echo ------------------------------------------------------------------------------
echo  [%N%/10]  %ID%   ^(target: at least %MIN% seconds^)
echo ------------------------------------------------------------------------------
echo.
echo   %TXT%
echo.
echo  Press a key, wait 3 seconds, then speak. Press  q  then Enter  to stop.
pause >nul
for %%C in (3 2 1) do (
  echo    %%C...
  timeout /t 1 /nobreak >nul
)
echo    RECORDING - press q then Enter when you finish
ffmpeg -hide_banner -loglevel warning -f dshow -i audio="%MIC%" -ac 1 -ar 48000 -c:a pcm_s16le -t 180 "%OUT%\%ID%.wav"
call :report "%OUT%\%ID%.wav" %MIN% %ID%
exit /b 0

REM ============================================================
:report
set "F=%~1"
set "RMIN=%~2"
set "DUR="
set "PEAK="
set "MEAN="
for /f "delims=" %%D in ('ffprobe -v error -show_entries format^=duration -of csv^=p^=0 "%F%" 2^>nul') do set "DUR=%%D"
for /f "tokens=2 delims=:" %%P in ('ffmpeg -hide_banner -i "%F%" -af volumedetect -f null - 2^>^&1 ^| findstr /C:"max_volume"') do set "PEAK=%%P"
for /f "tokens=2 delims=:" %%M in ('ffmpeg -hide_banner -i "%F%" -af volumedetect -f null - 2^>^&1 ^| findstr /C:"mean_volume"') do set "MEAN=%%M"
echo    -^> duration %DUR% s   peak%PEAK%   mean%MEAN%
for /f "tokens=1 delims=." %%I in ("%DUR%") do set "DSEC=%%I"
if not defined DSEC set "DSEC=0"
if %DSEC% LSS 20 echo    [!] under 20 s - validity gate will FAIL
if %DSEC% GEQ 20 if %DSEC% LSS %RMIN% echo    [!] shorter than the %RMIN% s target
echo %PEAK% | findstr /R /C:"-0\." >nul && echo    [!] CLIPPING - lower the input gain before the next prompt
echo %PEAK% | findstr /R /C:" 0\." >nul && echo    [!] CLIPPING - lower the input gain before the next prompt
echo %PEAK% | findstr /R /C:"-[3-9][0-9]\." >nul && echo    [!] level too low - raise the input gain before the next prompt
exit /b 0

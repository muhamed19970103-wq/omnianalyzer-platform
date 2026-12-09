@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
rem Double-click this file next to the built OmniAnalyzer.exe, or in the installed
rem folder. It writes every result to a log you can send back.
set LOG=%~dp0نتيجة-الاختبار.txt
set EXE=%~dp0OmniAnalyzer.exe
if not exist "%EXE%" set EXE=%ProgramFiles%\OmniAnalyzer\OmniAnalyzer.exe
echo OmniAnalyzer test > "%LOG%"
echo date: %DATE% %TIME% >> "%LOG%"
echo exe: %EXE% >> "%LOG%"
if not exist "%EXE%" (
  echo RESULT: exe not found >> "%LOG%"
  echo لم أجد OmniAnalyzer.exe بجانب هذا الملف ولا في Program Files.
  pause
  exit /b 1
)
echo. >> "%LOG%"
echo --- version --- >> "%LOG%"
"%EXE%" --version >> "%LOG%" 2>&1
echo --- check (builds the window, prints rows/columns/tabs, exits) --- >> "%LOG%"
"%EXE%" --check >> "%LOG%" 2>&1
echo --- startup log --- >> "%LOG%"
set OMNI_STARTUP_LOG=%LOG%.startup.txt
"%EXE%" --demo
echo. >> "%LOG%"
echo startup log written to %OMNI_STARTUP_LOG% >> "%LOG%"
type "%OMNI_STARTUP_LOG%" >> "%LOG%" 2>nul
echo.
echo خلص. الملف ده هو اللي تبعته: "%LOG%"
start "" "%LOG%"
pause

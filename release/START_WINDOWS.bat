@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
 echo Install 64-bit Python 3.11 or 3.12 from https://www.python.org/downloads/windows/ and enable the Python launcher.
 pause
 exit /b 1
)
if not exist .venv\Scripts\python.exe (
 py -3 -m venv .venv
 if errorlevel 1 goto fail
)
if not exist .venv\dependencies.ok (
 .venv\Scripts\python.exe -m pip install -r requirements.txt
 if errorlevel 1 goto fail
 echo installed> .venv\dependencies.ok
)
.venv\Scripts\python.exe setup_core.py
if errorlevel 1 goto fail
.venv\Scripts\python.exe app.py %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup or emulator failed. See error above.
pause
exit /b 1

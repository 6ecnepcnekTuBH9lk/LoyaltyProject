@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3.12 -m venv .venv
if not errorlevel 1 goto install
python -m venv .venv
if errorlevel 1 goto failed
:install
".venv\Scripts\python.exe" -m pip install -r requirements.txt -c constraints-tested.txt
if errorlevel 1 goto failed
echo Open http://127.0.0.1:8010 after the server starts.
".venv\Scripts\python.exe" run.py
pause
exit /b
:failed
echo Installation failed. Save this output and check docs\START_HERE.md.
pause
exit /b 1

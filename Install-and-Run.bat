@echo off
cd /d "%~dp0"
where py >nul 2>&1 || (echo Install Python 3.11 or 3.12 from python.org first.& pause & exit /b 1)
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
start "" .venv\Scripts\pythonw.exe gemini_voice.py
exit /b 0
:fail
echo Installation failed. See the error above.
pause

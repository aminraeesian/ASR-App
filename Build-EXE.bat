@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --onefile --windowed --name GeminiVoice --add-data "tinyasr_assets;tinyasr_assets" --collect-all sounddevice --collect-all _sounddevice_data --collect-all keyring --hidden-import pystray._win32 gemini_voice.py || goto fail
echo EXE: dist\GeminiVoice.exe
pause
exit /b 0
:fail
echo Build failed. See error above.
pause

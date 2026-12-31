@echo off
cd /d "%~dp0.."
.venv\Scripts\python.exe -m PyInstaller --onefile --windowed --name TinyVoice --specpath build --exclude-module requests --exclude-module keyring --hidden-import pystray._win32 --collect-all _sounddevice_data --add-data "../tinyasr_assets/bin/tinyasr.dll;tinyasr_assets/bin" --add-data "../tinyasr_assets/models/*.gz;tinyasr_assets/models" --add-data "../tinyasr_assets/native/LICENSE;tinyasr_assets" offline\tiny_voice.py

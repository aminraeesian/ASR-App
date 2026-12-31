# Tiny Voice 2.2

Offline voice typing for Windows x64. Run one edition at a time. Each EXE includes Python, TinyASR and all five model archives. Hold Ctrl+Space to dictate and release to finish. See [the Persian guide](offline/START-HERE-fa.txt).

| File | Persistent data | Start at login |
| --- | --- | --- |
| `dist/TinyVoice.exe` | `%APPDATA%\TinyVoice` | Optional |
| `dist/TinyVoice-Portable.exe` | `TinyVoiceData` beside the EXE | Disabled |

Distribute just the desired EXE. Put the portable version in a writable folder. To take your settings with you, quit from the tray and move its data folder too. Both editions use temporary files during execution.

## Build from source

Use 64-bit Python 3.11 or later with Tk. Put the Windows x64 ABI 10 DLL from the TinyASR native workflow in `tinyasr_assets/bin/tinyasr.dll`. The build requires the five archives listed in `model-sha256.txt`. Restore missing archives with the fetch script or copy them from a trusted local build.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r offline\requirements.txt
.\.venv\Scripts\python.exe fetch_models.py
.\.venv\Scripts\python.exe -m unittest discover -s offline
.\offline\Build.bat
```

Quit both editions before rebuilding. For development run `.\.venv\Scripts\python.exe offline\tiny_voice.py`. The build checks model hashes and native ABI, creates both EXEs in a temporary workspace under build, and prints their SHA-256 checksums.

The native implementation and attribution are in [tinyasr_assets/native](tinyasr_assets/native/README.md).

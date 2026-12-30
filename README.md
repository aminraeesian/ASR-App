# Gemini Voice 2.1 — Python (Windows/macOS)

Python source from the original 2.1 offline ZIP. The Windows runtime is built separately in GitHub Actions so end users do not need Rust or MSVC. The Rust app remains on main.

## Windows
Download the Windows x64 runtime artifact from the TinyASR Windows workflow, and place the DLL in `tinyasr_assets/bin/tinyasr.dll` and the five model archives in `tinyasr_assets/models/`. Then run Install-and-Run.bat or Build-EXE.bat. Setup Offline copies the prebuilt DLL and unpacks models locally. No runtime build on Windows.

The model archives are deliberately not committed to Git due to their size; `python fetch_models.py` restores the exact archives and verifies SHA-256. macOS source setup retains the original build fallback; macOS prebuilt library is not provided by this workflow.

See README-TinyASR.txt for original 2.1 details (its Windows first-time Rust prerequisite is superseded here).

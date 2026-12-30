@echo off
setlocal
cd /d "%~dp0"
where cargo >nul 2>&1 || (echo Install Rust stable from https://rustup.rs first. & goto :fail)
if defined VCToolsInstallDir goto :check_tools
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" goto :missing_tools
for /f "usebackq delims=" %%I in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSINSTALL=%%I"
if not defined VSINSTALL goto :missing_tools
call "%VSINSTALL%\VC\Auxiliary\Build\vcvars64.bat"
if errorlevel 1 goto :missing_tools
:check_tools
where link.exe >nul 2>&1 || goto :missing_tools
where cl.exe >nul 2>&1 || goto :missing_tools
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Fetch-Models.ps1"
if errorlevel 1 goto :fail
cargo build --release --locked
if errorlevel 1 goto :fail
if not exist dist\GeminiVoice mkdir dist\GeminiVoice
copy /Y target\release\gemini-voice.exe dist\GeminiVoice\GeminiVoice.exe >nul
if errorlevel 1 goto :fail
xcopy /E /I /Y assets dist\GeminiVoice\assets >nul
if errorlevel 1 goto :fail
echo Ready: dist\GeminiVoice\GeminiVoice.exe
echo Keep the assets folder beside the exe. End users do not need Rust or Python.
pause
exit /b 0
:missing_tools
echo MSVC linker or C++ tools missing. In Visual Studio Installer install Desktop development with C++ and a Windows SDK.
:fail
echo Build failed. See the error above.
pause
exit /b 1

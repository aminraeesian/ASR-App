@echo off
cd /d "%~dp0.."
.venv\Scripts\python.exe offline\release.py
exit /b %errorlevel%

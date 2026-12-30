#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
source ./Prepare-Mac.sh
python -m PyInstaller --noconfirm --clean --onedir --windowed --name GeminiVoice --osx-bundle-identifier com.geminivoice.app --add-data "tinyasr_assets:tinyasr_assets" --collect-all sounddevice --collect-all _sounddevice_data --collect-all keyring --hidden-import Quartz --hidden-import AppKit gemini_voice.py
/usr/libexec/PlistBuddy -c 'Add :NSMicrophoneUsageDescription string Gemini Voice records speech when you hold the dictation shortcut.' dist/GeminiVoice.app/Contents/Info.plist
/usr/libexec/PlistBuddy -c 'Set :CFBundleShortVersionString 2.1' dist/GeminiVoice.app/Contents/Info.plist
codesign --force --deep --sign - dist/GeminiVoice.app
echo "Built: $PWD/dist/GeminiVoice.app"

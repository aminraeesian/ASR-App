#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
command -v cargo >/dev/null || { echo "Install Rust stable from https://rustup.rs"; exit 1; }
xcode-select -p >/dev/null || { echo "Install Xcode Command Line Tools: xcode-select --install"; exit 1; }
bash Fetch-Models.sh
cargo build --release --locked
BUNDLE="dist/Gemini Voice.app"
mkdir -p "$BUNDLE/Contents/MacOS" "$BUNDLE/Contents/Resources"
cp target/release/gemini-voice "$BUNDLE/Contents/MacOS/GeminiVoice"
cp -R assets "$BUNDLE/Contents/Resources/"
cat > "$BUNDLE/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>GeminiVoice</string>
<key>CFBundleIdentifier</key><string>com.geminivoice.v3</string>
<key>CFBundleName</key><string>Gemini Voice</string>
<key>CFBundleDisplayName</key><string>Gemini Voice</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>3.0.0</string>
<key>CFBundleVersion</key><string>1</string>
<key>NSMicrophoneUsageDescription</key><string>Gemini Voice records your speech for dictation when you press the shortcut or test microphone.</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
codesign --force --deep --sign - "$BUNDLE"
echo "Ready: $BUNDLE"
echo "Grant microphone and Accessibility permissions to this app in macOS Settings."

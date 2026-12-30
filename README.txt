Gemini Voice — Windows 10/11, Python 3.11/3.12 recommended
1. Extract ZIP to a permanent directory. Install Python from python.org if needed.
2. Double-click Install-and-Run.bat. Paste your Google AI Studio key, Save, Test API.
3. Hide to tray. In a text field hold Ctrl+Space, speak, release. Keep focus in the field.
4. To create an EXE on Windows, run Build-EXE.bat. Output: dist/GeminiVoice.exe.
Settings: %APPDATA%\GeminiVoice\settings.json. API key stored through Windows Credential Manager (keyring).
Default model: gemini-3.5-flash-lite. Change it in settings; Available models lists generateContent models, not necessarily audio-capable. Test API tests text access only; dictation tests audio access.
Uses Google generateContent REST directly; no Aura, proxy, or OpenAI. Internet required. Audio sent to Google; free tier has quotas and Google may use data to improve products. Do not dictate confidential data without appropriate authorization. Disable billing on your Google project to avoid paid use. The app cannot verify billing tier.
Clipboard is overwritten by transcription. If focus changes, paste manually. Shortcut is not suppressed, so some programs may also react to it. Elevated/secure fields may not accept paste. Max recording 2 minutes. Windows GUI and real API have not been tested in the build environment.

Version 1.1 — Recording overlay
Close the old version from the system tray (Quit), extract this archive over the old folder, and run Install-and-Run.bat. Existing settings and API key are retained. The floating overlay shows audio amplitude and elapsed time while recording, and Processing while Gemini is responding. Disable it with Show recording overlay in Settings. Rebuild with Build-EXE.bat if you use the standalone EXE.

Version 1.2 — Editable model dropdown and dual API
Select or type any model ID. Refresh models fetches paginated model list using your key; not every listed model supports audio. API mode Auto selects Interactions for Transcribe and Generate Content for other models; route incompatibility errors may trigger the alternate API (same model). You can explicitly select either API. Test API records 4 seconds after confirmation and displays the transcript without pasting. Transcribe uses automatic language detection and smart/verbatim modes. Live WebSocket models are not supported. Existing settings and key are retained. The old text-only test description above is superseded. No live API or Windows runtime test was performed.

1.6: Record Hotkey saves the first valid modifier + key on key-down, updates the field and active listener immediately. Release keys before testing. No separate Save is required for the shortcut. Cancel ends diagnostics; it does not undo a captured shortcut. Other settings still require Save.

1.7: Record updates the active shortcut and field before disk persistence. Use detected key retries the last observed key-down. On macOS unnamed hardware keycodes and single keys are accepted; prefer modifier combinations to avoid accidental dictation. Modifier-only shortcuts are not supported.

1.8: macOS local hotkey recorder and separate global test; explicit Input Monitoring permission check. Windows keyboard handling unchanged. See README-mac.txt.

1.9: macOS modifier capture correction; Windows unchanged.

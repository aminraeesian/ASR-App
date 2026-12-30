#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
source ./Prepare-Mac.sh
python gemini_voice.py

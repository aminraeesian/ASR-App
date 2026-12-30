#!/bin/bash
# sourced by the two macOS launchers
PYTHON="${PYTHON_MAC:-python3.12}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
  echo 'Install Python 3.12 from https://www.python.org/downloads/macos/ and retry.' >&2; exit 1
fi
"$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3,12), "Python 3.12 required"'
if ! "$PYTHON" -c 'import tkinter'; then
  echo 'Tkinter missing. For Homebrew Python run: brew install python-tk@3.12' >&2
  exit 1
fi
"$PYTHON" -m venv .venv-mac312
source .venv-mac312/bin/activate
python -m pip install -r requirements.txt

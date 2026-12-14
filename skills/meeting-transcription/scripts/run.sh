#!/usr/bin/env bash
# Bootstrap a cached venv with a local Whisper backend, then run transcribe.py.
# Usage: run.sh <recording file or Zoom folder> --out-dir <dir> [transcribe.py options]
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CACHE="${MEETING_TX_HOME:-$HOME/.cache/meeting-transcription}"
VENV="$CACHE/venv"

command -v ffmpeg >/dev/null || { echo "ERROR: ffmpeg not found. Install it: brew install ffmpeg" >&2; exit 2; }

if [[ "$(uname -s)" == "Darwin" && "$(uname -m)" == "arm64" ]]; then
  BACKEND=mlx; PKG=mlx-whisper; MOD=mlx_whisper
else
  BACKEND=faster; PKG=faster-whisper; MOD=faster_whisper
fi

PY="${PYTHON:-python3}"
if [[ ! -x "$VENV/bin/python" ]]; then
  echo "Creating venv at $VENV ..." >&2
  mkdir -p "$CACHE"
  "$PY" -m venv "$VENV"
fi
if ! "$VENV/bin/python" -c "import $MOD" 2>/dev/null; then
  echo "Installing $PKG into $VENV ..." >&2
  "$VENV/bin/pip" install -q --disable-pip-version-check "$PKG"
fi

exec "$VENV/bin/python" -I "$HERE/transcribe.py" --backend "$BACKEND" "$@"

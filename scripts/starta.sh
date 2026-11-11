#!/bin/bash
# Startar ett redan installerat launchd-jobb, eller kör en mätning direkt.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="se.idealis.ai-matare"
UID_NUM="$(id -u)"
DEST="${HOME:?}/Library/LaunchAgents/${LABEL}.plist"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "launchd finns bara på macOS." >&2
  exit 1
fi
if [[ ! -f "${DEST}" ]]; then
  echo "Jobbet är inte installerat. Kör scripts/installera.sh" >&2
  exit 1
fi

if ! launchctl kickstart -k "gui/${UID_NUM}/${LABEL}"; then
  launchctl start "${LABEL}"
fi
echo "Startat ${LABEL}."
echo "En extra mätning kan köras direkt med: python3 ${ROOT}/matare.py samla"

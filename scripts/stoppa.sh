#!/bin/bash
# Stoppar jobbet men lämnar plist, databas och rapport kvar.
set -euo pipefail

LABEL="se.idealis.ai-matare"
UID_NUM="$(id -u)"
DEST="${HOME:?}/Library/LaunchAgents/${LABEL}.plist"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "launchd finns bara på macOS." >&2
  exit 1
fi

launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || launchctl unload "${DEST}" 2>/dev/null || true
echo "Stoppat ${LABEL}. Databasen är orörd."

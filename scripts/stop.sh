#!/bin/bash
# Stops the job but leaves the plist, database, and report in place.
set -euo pipefail

LABEL="se.idealis.ai-matare"
UID_NUM="$(id -u)"
DEST="${HOME:?}/Library/LaunchAgents/${LABEL}.plist"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "launchd exists only on macOS." >&2
  exit 1
fi

launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || launchctl unload "${DEST}" 2>/dev/null || true
echo "Stopped ${LABEL}. The database is untouched."

#!/bin/bash
# Removes the launchd job. The database and report are left in place.
set -euo pipefail

LABEL="se.idealis.ai-matare"
UID_NUM="$(id -u)"
DEST="${HOME:?}/Library/LaunchAgents/${LABEL}.plist"
DATA="${HOME}/Library/Application Support/ai-matare"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "launchd exists only on macOS." >&2
  exit 1
fi

launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
if [[ -f "${DEST}" ]]; then
  launchctl unload "${DEST}" 2>/dev/null || true
  rm -f "${DEST}"
fi

echo "Uninstalled ${LABEL}."
echo "Measurements remain in: ${DATA}"
echo "Delete that folder yourself if you want to erase the history."

#!/bin/bash
# Tar bort launchd-jobbet. Databasen och rapporten lämnas kvar.
set -euo pipefail

LABEL="se.idealis.ai-matare"
UID_NUM="$(id -u)"
DEST="${HOME:?}/Library/LaunchAgents/${LABEL}.plist"
DATA="${HOME}/Library/Application Support/ai-matare"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "launchd finns bara på macOS." >&2
  exit 1
fi

launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
if [[ -f "${DEST}" ]]; then
  launchctl unload "${DEST}" 2>/dev/null || true
  rm -f "${DEST}"
fi

echo "Avinstallerat ${LABEL}."
echo "Mätningar ligger kvar i: ${DATA}"
echo "Ta bort den mappen själv om du vill radera historiken."

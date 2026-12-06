#!/bin/bash
# Starts an already installed launchd job, or tells you how to run one measurement now.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="se.idealis.ai-matare"
UID_NUM="$(id -u)"
DEST="${HOME:?}/Library/LaunchAgents/${LABEL}.plist"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "launchd exists only on macOS." >&2
  exit 1
fi
if [[ ! -f "${DEST}" ]]; then
  echo "The job is not installed. Run scripts/install.sh" >&2
  exit 1
fi

if ! launchctl kickstart -k "gui/${UID_NUM}/${LABEL}"; then
  launchctl start "${LABEL}"
fi
echo "Started ${LABEL}."
echo "An extra measurement can be run now with: python3 ${ROOT}/matare.py samla"

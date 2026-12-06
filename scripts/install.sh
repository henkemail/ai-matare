#!/bin/bash
# Writes the launchd plist with real paths and starts the job in your user session.
# Requires macOS. Do not run with sudo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="$(command -v python3)"
if [[ -z "${PYTHON}" ]]; then
  echo "python3 is missing." >&2
  exit 1
fi
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "launchd exists only on macOS. The plist template is in launchd/." >&2
  exit 1
fi

HOME_DIR="${HOME:?HOME is missing}"
DEST="${HOME_DIR}/Library/LaunchAgents/se.idealis.ai-matare.plist"
LABEL="se.idealis.ai-matare"
UID_NUM="$(id -u)"

mkdir -p \
  "${HOME_DIR}/Library/LaunchAgents" \
  "${HOME_DIR}/Library/Logs/ai-matare" \
  "${HOME_DIR}/Library/Application Support/ai-matare"

python3 - "${ROOT}/launchd/${LABEL}.plist.example" "${DEST}" "${PYTHON}" "${ROOT}/matare.py" "${ROOT}" "${HOME_DIR}" <<'PY'
import pathlib, sys
src, dest, python, script, repo, home = sys.argv[1:]
text = pathlib.Path(src).read_text(encoding="utf-8")
for needle, value in {
    "__PYTHON__": python,
    "__SCRIPT__": script,
    "__REPO__": repo,
    "__HOME__": home,
}.items():
    if needle not in text:
        raise SystemExit(f"the template is missing {needle}")
    text = text.replace(needle, value)
path = pathlib.Path(dest)
path.write_text(text, encoding="utf-8")
path.chmod(0o644)
print(dest)
PY

launchctl bootout "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true
if ! launchctl bootstrap "gui/${UID_NUM}" "${DEST}"; then
  launchctl unload "${DEST}" 2>/dev/null || true
  launchctl load "${DEST}"
fi
launchctl enable "gui/${UID_NUM}/${LABEL}" 2>/dev/null || true

echo "Installed: ${DEST}"
echo "The first measurement starts now, then every 15 minutes."
echo "Report: ${HOME_DIR}/Library/Application Support/ai-matare/rapport.html"

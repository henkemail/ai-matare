#!/bin/bash
# Skriver launchd-plisten med riktiga sökvägar och startar jobbet i din användarsession.
# Kräver macOS. Kör inte med sudo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="$(command -v python3)"
if [[ -z "${PYTHON}" ]]; then
  echo "python3 saknas." >&2
  exit 1
fi
if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "launchd finns bara på macOS. Plist-mallen ligger i launchd/." >&2
  exit 1
fi

HOME_DIR="${HOME:?HOME saknas}"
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
        raise SystemExit(f"mallen saknar {needle}")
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

echo "Installerat: ${DEST}"
echo "Första mätningen startar nu, sedan var 15:e minut."
echo "Rapport: ${HOME_DIR}/Library/Application Support/ai-matare/rapport.html"

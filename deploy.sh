#!/usr/bin/env bash
set -euo pipefail

LOCAL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -z "${REMOTE_HOST:-}" ] && [ -f "${LOCAL_DIR}/.env" ]; then
  REMOTE_HOST="$(grep -E '^REMOTE_HOST=' "${LOCAL_DIR}/.env" | tail -n 1 | cut -d= -f2- | tr -d '\r' || true)"
fi
if [ -z "${REMOTE_DIR:-}" ] && [ -f "${LOCAL_DIR}/.env" ]; then
  REMOTE_DIR="$(grep -E '^REMOTE_DIR=' "${LOCAL_DIR}/.env" | tail -n 1 | cut -d= -f2- | tr -d '\r' || true)"
fi

REMOTE_HOST="${REMOTE_HOST:-}"
REMOTE_DIR="${REMOTE_DIR:-~/UserBotTG}"

if [ -z "${REMOTE_HOST}" ]; then
  echo "Error: Set REMOTE_HOST=user@host in .env or environment." >&2
  exit 1
fi

echo "Syncing ${LOCAL_DIR}/ to ${REMOTE_HOST}:${REMOTE_DIR}/ ..."
rsync -avz \
  --exclude '.venv/' \
  --exclude '__pycache__/' \
  --exclude '.git/' \
  --exclude '.env' \
  --exclude '*.session*' \
  --exclude 'credentials.json' \
  --exclude '.afk_state.json' \
  --exclude '.kang_state.json' \
  --exclude '.listenbrainz_state.json' \
  --exclude 'quotes_data/' \
  "${LOCAL_DIR}/" "${REMOTE_HOST}:${REMOTE_DIR}/"

echo "Updating remote permissions, dependencies (if changed), and restarting service ..."
ssh "${REMOTE_HOST}" bash -s -- "${REMOTE_DIR}" <<'EOF'
set -euo pipefail
REMOTE_DIR="$1"
# Expand leading ~ if passed literally
REMOTE_DIR="${REMOTE_DIR/#\~/$HOME}"
cd "${REMOTE_DIR}"

if [ -f .env ]; then
  chmod 600 .env
fi
shopt -s nullglob
for f in *.session*; do
  chmod 600 "${f}"
done
shopt -u nullglob

HASH_FILE=".venv/.requirements.sha256"
CURRENT_HASH="$(sha256sum requirements.txt | awk '{print $1}')"
STORED_HASH=""
if [ -f "${HASH_FILE}" ]; then
  STORED_HASH="$(cat "${HASH_FILE}")"
fi

if [ "${CURRENT_HASH}" != "${STORED_HASH}" ]; then
  echo "requirements.txt changed; updating dependencies..."
  .venv/bin/pip install -r requirements.txt
  echo "${CURRENT_HASH}" > "${HASH_FILE}"
else
  echo "requirements.txt unchanged; skipping pip install."
fi

systemctl --user restart tg-userbot.service
systemctl --user is-active tg-userbot.service
EOF

#!/usr/bin/env bash
set -euo pipefail

SERVICE="tg-userbot.service"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -z "${REMOTE_HOST:-}" ] && [ -f "${SCRIPT_DIR}/.env" ]; then
  REMOTE_HOST="$(grep -E '^REMOTE_HOST=' "${SCRIPT_DIR}/.env" | tail -n 1 | cut -d= -f2- | tr -d '\r' || true)"
fi
REMOTE_HOST="${REMOTE_HOST:-}"

is_local_service() {
  [ -f "${HOME}/.config/systemd/user/${SERVICE}" ]
}

require_remote_host() {
  if [ -z "${REMOTE_HOST}" ]; then
    echo "Error: Set REMOTE_HOST=user@host in .env or environment." >&2
    exit 1
  fi
}

run_cmd() {
  local cmd="$1"
  if is_local_service; then
    bash -c "${cmd}"
  else
    require_remote_host
    ssh "${REMOTE_HOST}" bash -s <<EOF
${cmd}
EOF
  fi
}

run_tty_cmd() {
  local cmd="$1"
  if is_local_service; then
    bash -c "${cmd}"
  else
    require_remote_host
    ssh -t "${REMOTE_HOST}" "bash -c '${cmd}'"
  fi
}

usage() {
  cat <<'EOF'
Usage: ./manage.sh <command> [args]

Manage tg-userbot.service locally (when run on the server) or remotely over SSH.

Commands:
  status        Show systemd service status
  start         Start the userbot service
  stop          Stop the userbot service
  restart       Restart the userbot service
  logs [N]      Show the last N log lines (default: 50)
  follow|tail   Live-stream service logs (Ctrl+C to stop)
  deploy        Sync local changes to the server and restart via deploy.sh
  pull          Pull server-generated plugins and requirements.txt to laptop
  plugins       List active plugin files in plugins/
  help          Show this help message

Environment / .env overrides:
  REMOTE_HOST   SSH target (e.g. user@your-server)

Examples:
  ./manage.sh status
  ./manage.sh logs 100
  ./manage.sh follow
  ./manage.sh deploy
EOF
}

cmd="${1:-help}"
shift || true

case "${cmd}" in
  status)
    run_cmd "systemctl --user status --no-pager ${SERVICE}"
    ;;
  start)
    run_cmd "systemctl --user start ${SERVICE} && systemctl --user is-active ${SERVICE}"
    ;;
  stop)
    run_cmd "systemctl --user stop ${SERVICE} && (systemctl --user is-active ${SERVICE} || true)"
    ;;
  restart)
    run_cmd "systemctl --user restart ${SERVICE} && systemctl --user is-active ${SERVICE}"
    ;;
  logs)
    lines="${1:-50}"
    if ! [[ "${lines}" =~ ^[0-9]+$ ]]; then
      echo "Error: log line count must be a positive integer, got '${lines}'." >&2
      exit 1
    fi
    run_cmd "journalctl --user -u ${SERVICE} -n ${lines} --no-pager"
    ;;
  follow|tail)
    run_tty_cmd "journalctl --user -u ${SERVICE} -f"
    ;;
  deploy)
    if is_local_service; then
      echo "Error: 'deploy' must be run from your local machine, not on the server." >&2
      exit 1
    fi
    exec "${SCRIPT_DIR}/deploy.sh"
    ;;
  pull)
    if is_local_service; then
      echo "Error: 'pull' must be run from your local machine, not on the server." >&2
      exit 1
    fi
    require_remote_host
    echo "Pulling plugins/ and requirements.txt from ${REMOTE_HOST}:~/UserBotTG/ ..."
    rsync -avzu --exclude '__pycache__/' "${REMOTE_HOST}:~/UserBotTG/plugins/" "${SCRIPT_DIR}/plugins/"
    rsync -avzu "${REMOTE_HOST}:~/UserBotTG/requirements.txt" "${SCRIPT_DIR}/requirements.txt"
    ;;
  plugins)
    if [ ! -d "${SCRIPT_DIR}/plugins" ]; then
      echo "Error: plugins directory not found at ${SCRIPT_DIR}/plugins" >&2
      exit 1
    fi
    shopt -s nullglob
    found=0
    for f in "${SCRIPT_DIR}/plugins/"*.py; do
      base="$(basename "${f}")"
      if [ "${base}" = "__init__.py" ] || [ "${base}" = "registry.py" ] || [ "${base}" = "inline.py" ]; then
        continue
      fi
      echo "${base}"
      found=1
    done
    shopt -u nullglob
    if [ "${found}" -eq 0 ]; then
      echo "(no plugins found)"
    fi
    ;;
  help|-h|--help)
    usage
    ;;
  *)
    echo "Unknown command: ${cmd}" >&2
    echo "" >&2
    usage >&2
    exit 1
    ;;
esac

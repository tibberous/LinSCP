#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export LINSCP_CONFIG_PATH="${LINSCP_CONFIG_PATH:-$PWD/config.ini}"
export LINSCP_DB_PATH="${LINSCP_DB_PATH:-$PWD/linscp.sqlite3}"

LOG_PATH="${LINSCP_BUILD_LOG:-$PWD/linscp-build.log}"

if [[ "${LINSCP_BUILD_LOG_ACTIVE:-0}" != "1" ]]; then
  export LINSCP_BUILD_LOG_ACTIVE=1
  rm -f "$LOG_PATH"
  echo "[LinSCP] Root build launcher"
  echo "[LinSCP] Logging this run to: $LOG_PATH"
  set +e
  bash "$0" "$@" 2>&1 | tee "$LOG_PATH"
  status=${PIPESTATUS[0]}
  set -e
  if [[ "$status" != "0" ]]; then
    echo
    echo "[LinSCP] FAILED with exit code $status"
    echo "[LinSCP] Saved full log: $LOG_PATH"
    echo "[LinSCP] Useful error tail command: tail -n 160 '$LOG_PATH'"
  else
    echo
    echo "[LinSCP] Finished successfully. Full log: $LOG_PATH"
  fi
  exit "$status"
fi

echo "[LinSCP] Root build launcher"
echo "[LinSCP] This installs/checks Ubuntu/Fedora dependencies, builds LinSCP, runs smoke checks, and launches the app when possible."

if [[ ! -x ./scripts/first-run.sh ]]; then
  echo "[LinSCP] ERROR: scripts/first-run.sh is missing. This checkout is incomplete." >&2
  exit 2
fi

exec ./scripts/first-run.sh "$@"

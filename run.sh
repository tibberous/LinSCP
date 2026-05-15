#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export LINSCP_CONFIG_PATH="${LINSCP_CONFIG_PATH:-$PWD/config.ini}"
export LINSCP_DB_PATH="${LINSCP_DB_PATH:-$PWD/linscp.sqlite3}"
if [[ ! -x ./linscp ]]; then
  echo "[LinSCP] ./linscp is missing; building first..."
  ./build.sh
fi
exec ./linscp "$@"

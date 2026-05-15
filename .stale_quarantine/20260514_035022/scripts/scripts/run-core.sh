#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x ./linscp ]]; then
  echo "[LinSCP] ./linscp is missing; running scripts/build-core.sh first"
  ./scripts/build-core.sh
fi
exec ./linscp "$@"

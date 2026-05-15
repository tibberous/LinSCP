#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${CXX:=g++}"
: "${JOBS:=2}"
echo "[LinSCP] compiler: $($CXX --version | head -n 1)"
echo "[LinSCP] building full test suite and core runner"
make clean
make -j"$JOBS" CXX="$CXX" all
make -j"$JOBS" CXX="$CXX" check-core

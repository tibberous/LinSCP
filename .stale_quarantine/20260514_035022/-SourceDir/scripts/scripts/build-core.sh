#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${CXX:=g++}"
: "${JOBS:=2}"
echo "[LinSCP] compiler: $($CXX --version | head -n 1)"
echo "[LinSCP] building runnable core only"
make clean
make -j"$JOBS" CXX="$CXX" linscp
make -j"$JOBS" CXX="$CXX" check-core
echo "[LinSCP] runnable: ./linscp"

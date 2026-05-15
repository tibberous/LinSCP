#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if command -v dnf >/dev/null 2>&1; then
  echo "[LinSCP] Fedora-style host detected; install with: sudo dnf install -y gcc-c++ make"
elif command -v apt-get >/dev/null 2>&1; then
  echo "[LinSCP] Debian-style host detected; install with: sudo apt-get install -y g++ make"
else
  echo "[LinSCP] Unknown distro package manager; require g++ and make" >&2
fi
CXX=${CXX:-g++} JOBS=${JOBS:-2} ./scripts/build-linux.sh

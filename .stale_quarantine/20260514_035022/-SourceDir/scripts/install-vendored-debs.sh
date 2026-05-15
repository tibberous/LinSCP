#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEBS_DIR="$ROOT/debs"
MODE="${1:-install}"

missing=0
for tool in dpkg-deb dpkg; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "[LinSCP debs] missing tool: $tool" >&2
    missing=1
  fi
done
if [[ "$missing" -ne 0 ]]; then
  echo "[LinSCP debs] Debian package installation is unavailable on this system." >&2
  echo "[LinSCP debs] Fedora users should run: sudo dnf install -y openssh-clients" >&2
  exit 127
fi

if [[ ! -d "$DEBS_DIR" ]]; then
  echo "[LinSCP debs] missing directory: $DEBS_DIR" >&2
  exit 1
fi

mapfile -t packages < <(find "$DEBS_DIR" -maxdepth 1 -type f -name '*.deb' | sort)
if [[ "${#packages[@]}" -eq 0 ]]; then
  echo "[LinSCP debs] no .deb packages found in $DEBS_DIR" >&2
  exit 1
fi

if [[ -f "$DEBS_DIR/SHA256SUMS.txt" ]]; then
  echo "[LinSCP debs] verifying SHA256SUMS"
  (cd "$ROOT" && sha256sum -c debs/SHA256SUMS.txt)
fi

if [[ "$MODE" == "--check" || "$MODE" == "check" ]]; then
  echo "[LinSCP debs] packages staged in $DEBS_DIR:"
  for deb in "${packages[@]}"; do
    echo "--- $(basename "$deb")"
    dpkg-deb -f "$deb" Package Version Architecture Depends | sed 's/^/    /'
  done
  if command -v sftp >/dev/null 2>&1; then
    echo "[LinSCP debs] sftp already available: $(command -v sftp)"
    sftp -h 2>&1 | head -n 2 || true
  else
    echo "[LinSCP debs] sftp is not currently on PATH. Install staged packages or distro package."
  fi
  exit 0
fi

if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  echo "[LinSCP debs] root is required to install .deb packages." >&2
  echo "[LinSCP debs] Try: sudo $0" >&2
  exit 1
fi

set +e
dpkg -i "${packages[@]}"
rc=$?
set -e
if [[ "$rc" -ne 0 ]]; then
  echo "[LinSCP debs] dpkg reported missing dependencies." >&2
  echo "[LinSCP debs] Currently staged: openssh-client + libfido2-1." >&2
  echo "[LinSCP debs] If libfido2-1 reports a libcbor0.10 dependency, download this amd64 Debian trixie package into /debs:" >&2
  echo "[LinSCP debs] https://ftp.debian.org/debian/pool/main/libc/libcbor/libcbor0.10_0.10.2-2_amd64.deb" >&2
  echo "[LinSCP debs] Expected SHA256: 2457686e375dcb7567ba01da6638a0711e2a55725d084d65de44dd11bb1f52e2" >&2
  echo "[LinSCP debs] If libfido2-1 itself is missing, download this package too:" >&2
  echo "[LinSCP debs] https://ftp.debian.org/debian/pool/main/libf/libfido2/libfido2-1_1.15.0-1+b1_amd64.deb" >&2
  echo "[LinSCP debs] Then rerun: sudo $0" >&2
  exit "$rc"
fi

if command -v sftp >/dev/null 2>&1; then
  echo "[LinSCP debs] OpenSSH sftp ready: $(command -v sftp)"
else
  echo "[LinSCP debs] installed packages, but sftp is still not on PATH" >&2
  exit 1
fi

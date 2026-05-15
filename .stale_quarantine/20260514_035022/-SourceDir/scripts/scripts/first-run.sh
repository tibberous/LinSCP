#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

log() { printf '[LinSCP First Run] %s\n' "$*"; }
warn() { printf '[LinSCP First Run] WARN: %s\n' "$*" >&2; }
have_cmd() { command -v "$1" >/dev/null 2>&1; }

usage() {
  cat <<'USAGE'
LinSCP first-run launcher

Run from the extracted LinSCP folder:
  make
  ./build.sh

Options are passed through to the distro helper:
  --dry-run       Print actions without installing/building/launching.
  --deps-only     Install/check dependencies only.
  --no-install    Do not run apt/dnf; only report missing tools.
  --no-build      Skip build.
  --no-tests      Skip smoke checks.
  --no-launch     Do not launch the GUI/CLI at the end.
  --gui           Force GUI launch.
  --cli           Force CLI status launch.
  --help          Show this help.
USAGE
}

for arg in "$@"; do
  case "$arg" in
    --help|-h) usage; exit 0 ;;
  esac
done

if [[ -r /etc/os-release ]]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  OS_ID="${ID:-}"
  OS_LIKE="${ID_LIKE:-}"
else
  OS_ID=""
  OS_LIKE=""
fi

if have_cmd apt-get || [[ "$OS_ID" == "ubuntu" || "$OS_ID" == "debian" || "$OS_LIKE" == *debian* ]]; then
  if [[ ! -x ./scripts/ubuntu-first-run.sh ]]; then
    warn "scripts/ubuntu-first-run.sh is missing. This checkout is incomplete."
    exit 2
  fi
  log "Detected Ubuntu/Debian-style system; using apt first-run helper."
  exec ./scripts/ubuntu-first-run.sh "$@"
fi

if have_cmd dnf || [[ "$OS_ID" == "fedora" || "$OS_LIKE" == *fedora* || "$OS_LIKE" == *rhel* ]]; then
  if [[ ! -x ./scripts/fedora-first-run.sh ]]; then
    warn "scripts/fedora-first-run.sh is missing. This checkout is incomplete."
    exit 2
  fi
  log "Detected Fedora/RHEL-style system; using dnf first-run helper."
  exec ./scripts/fedora-first-run.sh "$@"
fi

warn "Could not detect apt-get or dnf."
warn "Install build tools manually, then run: make build-only && ./linscp-gui"
warn "Ubuntu package line: sudo apt-get update && sudo apt-get install -y build-essential make g++ libsqlite3-dev sqlite3 python3 python3-tk openssh-client sshpass curl imagemagick graphicsmagick librsvg2-bin ghostscript"
warn "Fedora package line: sudo dnf install -y gcc gcc-c++ make sqlite sqlite-devel python3 python3-tkinter openssh-clients sshpass curl"
exit 127

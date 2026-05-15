#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

INSTALL_MODE="auto"
DO_BUILD=1
DO_TESTS=1
DO_LAUNCH=1
LAUNCH_MODE="auto"
DRY_RUN=0
DEPS_ONLY=0
JOBS="${JOBS:-2}"
CXX_BIN="${CXX:-g++}"

REQUIRED_UBUNTU_PACKAGES=(
  ca-certificates
  build-essential
  g++
  make
  pkg-config
  sqlite3
  libsqlite3-dev
  python3
  python3-tk
  openssh-client
  sshpass
  curl
)
OPTIONAL_UBUNTU_PACKAGES=(
  libargon2-1
  libargon2-dev
  argon2
  python3-pil
  imagemagick
  graphicsmagick
  librsvg2-bin
  ghostscript
  desktop-file-utils
  rpm
  fuse
  libfuse2
)

usage() {
  cat <<'USAGE'
LinSCP Ubuntu first-run helper

Usage:
  ./build.sh [options]
  make
  make first-run
  make ubuntu-first-run

Options:
  --dry-run       Print what would happen; do not install/build/launch.
  --deps-only     Install/check Ubuntu dependencies only.
  --no-install    Do not run apt-get; only report missing tools.
  --no-build      Skip build.
  --no-tests      Skip LinSCP smoke checks after build.
  --no-launch     Do not launch the GUI/CLI at the end.
  --gui           Force GUI launch at the end.
  --cli           Force CLI status launch at the end.
  --help          Show this help.

Environment:
  JOBS=N          Parallel build jobs. Default: 2.
  CXX=compiler    C++ compiler. Default: g++.
USAGE
}

SKIP_NEXT_LAUNCHER_ARG=0
for arg in "$@"; do
  if [[ "$SKIP_NEXT_LAUNCHER_ARG" == "1" ]]; then
    echo "[LinSCP Ubuntu] WARN: Ignoring launcher/build wrapper value: $arg" >&2
    SKIP_NEXT_LAUNCHER_ARG=0
    continue
  fi
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --deps-only) DO_BUILD=0; DO_TESTS=0; DO_LAUNCH=0; DEPS_ONLY=1 ;;
    --no-install) INSTALL_MODE="never" ;;
    --no-build) DO_BUILD=0 ;;
    --no-tests) DO_TESTS=0 ;;
    --no-launch) DO_LAUNCH=0 ;;
    --gui) LAUNCH_MODE="gui" ;;
    --cli) LAUNCH_MODE="cli" ;;
    --help|-h) usage; exit 0 ;;
    --assets-dir|--asset-dir|--assetsdir)
      echo "[LinSCP Ubuntu] WARN: Ignoring launcher/build wrapper argument: $arg" >&2
      SKIP_NEXT_LAUNCHER_ARG=1
      ;;
    --assets-dir=*|--asset-dir=*|--assetsdir=*|{}|assets|dir|assets-dir)
      echo "[LinSCP Ubuntu] WARN: Ignoring launcher/build wrapper argument: $arg" >&2
      ;;
    *) echo "[LinSCP Ubuntu] WARN: Ignoring unknown launcher argument instead of aborting first run: $arg" >&2 ;;
  esac
done

log() { printf '[LinSCP Ubuntu] %s\n' "$*"; }
warn() { printf '[LinSCP Ubuntu] WARN: %s\n' "$*" >&2; }
have_cmd() { command -v "$1" >/dev/null 2>&1; }
python_has_tk() { python3 - <<'PY' >/dev/null 2>&1
import tkinter
PY
}

print_package_plan() {
  echo "sudo apt-get update"
  echo "sudo apt-get install -y --no-install-recommends ${REQUIRED_UBUNTU_PACKAGES[*]}"
  echo "sudo apt-get install -y ${OPTIONAL_UBUNTU_PACKAGES[*]}"
}

apt_runner() {
  if [[ "$(id -u)" == "0" ]]; then
    printf '%s\0' apt-get
  elif have_cmd sudo; then
    printf '%s\0%s\0' sudo apt-get
  else
    return 1
  fi
}

install_one_package() {
  local pkg="$1"
  local runner=()
  while IFS= read -r -d '' part; do runner+=("$part"); done < <(apt_runner || true)
  if [[ "${#runner[@]}" == "0" ]]; then
    warn "sudo is missing and this is not root. Cannot auto-install package: $pkg"
    return 1
  fi
  if dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q 'install ok installed'; then
    return 0
  fi
  log "Installing Ubuntu package: $pkg"
  DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a APT_LISTCHANGES_FRONTEND=none "${runner[@]}" install -y --no-install-recommends "$pkg"
}

sqlite_header_available() {
  have_cmd "$CXX_BIN" || return 1
  local tmp_src tmp_obj tmp_log
  tmp_src="$(mktemp /tmp/linscp-sqlite-header-XXXXXX.cpp)"
  tmp_obj="$(mktemp /tmp/linscp-sqlite-header-XXXXXX.o)"
  tmp_log="$(mktemp /tmp/linscp-sqlite-header-XXXXXX.log)"
  printf '#include <sqlite3.h>\nint main(){return sqlite3_libversion_number() > 0 ? 0 : 1;}\n' > "$tmp_src"
  if "$CXX_BIN" -std=c++17 -c "$tmp_src" -o "$tmp_obj" >"$tmp_log" 2>&1; then
    rm -f "$tmp_src" "$tmp_obj" "$tmp_log"
    return 0
  fi
  warn "sqlite3.h compile probe failed. Compiler output:"
  sed 's/^/[LinSCP Ubuntu]   /' "$tmp_log" >&2 || true
  rm -f "$tmp_src" "$tmp_obj" "$tmp_log"
  return 1
}

install_sqlite_devel() {
  log "Verifying SQLite development headers before compile."
  if sqlite_header_available; then
    log "SQLite header check passed: sqlite3.h is available to $CXX_BIN."
    return 0
  fi
  if ! have_cmd apt-get || [[ "$INSTALL_MODE" == "never" ]]; then
    warn "sqlite3.h is missing and auto-install is unavailable/disabled."
    warn "On Ubuntu run: sudo apt-get update && sudo apt-get install -y libsqlite3-dev sqlite3"
    return 1
  fi
  install_one_package libsqlite3-dev || true
  install_one_package sqlite3 || true
  sqlite_header_available && return 0
  warn "sqlite3.h is still missing after libsqlite3-dev install attempt."
  if [[ -f /usr/include/sqlite3.h ]]; then
    warn "/usr/include/sqlite3.h exists, but $CXX_BIN cannot compile against it. This is likely a compiler or include-path problem."
  fi
  warn "Try: sudo apt-get update && sudo apt-get install -y --reinstall libsqlite3-dev sqlite3 build-essential g++"
  return 1
}


repair_apt_state() {
  local runner=()
  while IFS= read -r -d '' part; do runner+=("$part"); done < <(apt_runner || true)
  if [[ "${#runner[@]}" == "0" ]]; then
    return 0
  fi
  log "Checking apt/dpkg state before dependency install."
  DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a APT_LISTCHANGES_FRONTEND=none "${runner[@]}" -f install -y || true
  if command -v dpkg >/dev/null 2>&1; then
    if [[ "$(id -u)" == "0" ]]; then
      DEBIAN_FRONTEND=noninteractive dpkg --configure -a || true
    elif have_cmd sudo; then
      DEBIAN_FRONTEND=noninteractive sudo dpkg --configure -a || true
    fi
  fi
}

install_ubuntu_packages() {
  if ! have_cmd apt-get; then
    warn "apt-get was not found. This helper can auto-install on Ubuntu/Debian; on this OS install equivalent packages manually."
    print_package_plan
    return 0
  fi
  if [[ "$INSTALL_MODE" == "never" ]]; then
    log "Auto-install disabled by --no-install. Package plan:"
    print_package_plan
    return 0
  fi
  if [[ "$DRY_RUN" == "1" ]]; then
    print_package_plan
    return 0
  fi

  local runner=()
  while IFS= read -r -d '' part; do runner+=("$part"); done < <(apt_runner || true)
  if [[ "${#runner[@]}" == "0" ]]; then
    warn "sudo is missing and this is not root. Cannot auto-install Ubuntu packages."
    print_package_plan
    return 1
  fi

  repair_apt_state

  log "Refreshing apt package metadata."
  DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a APT_LISTCHANGES_FRONTEND=none "${runner[@]}" update

  local required_failed=0
  log "Installing required Ubuntu build/runtime packages one at a time so one bad package cannot skip g++."
  for pkg in "${REQUIRED_UBUNTU_PACKAGES[@]}"; do
    if ! install_one_package "$pkg"; then
      warn "Required package failed: $pkg"
      required_failed=1
    fi
  done

  if ! have_cmd "$CXX_BIN" && [[ "$CXX_BIN" == "g++" ]]; then
    warn "g++ is still missing after required package pass; forcing build-essential/g++ install before build."
    install_one_package build-essential || required_failed=1
    install_one_package g++ || required_failed=1
  fi

  if ! install_sqlite_devel; then
    required_failed=1
  fi

  for pkg in "${OPTIONAL_UBUNTU_PACKAGES[@]}"; do
    install_one_package "$pkg" || warn "Optional package failed or is unavailable on this Ubuntu release: $pkg"
  done

  if [[ "$required_failed" == "1" ]]; then
    warn "One or more required Ubuntu packages failed to install. Build will stop before compile if tools are still missing."
  fi
}

check_tools() {
  local missing=()
  have_cmd "$CXX_BIN" || missing+=("$CXX_BIN")
  have_cmd make || missing+=("make")
  have_cmd python3 || missing+=("python3")
  have_cmd sqlite3 || missing+=("sqlite3")
  have_cmd ssh || missing+=("ssh/openssh-client")
  have_cmd sftp || missing+=("sftp/openssh-client")
  have_cmd sshpass || missing+=("sshpass/sshpass")
  have_cmd curl || missing+=("curl")
  sqlite_header_available || missing+=("sqlite3.h/libsqlite3-dev")
  python_has_tk || missing+=("python3-tk")
  if ((${#missing[@]})); then
    warn "Still missing after dependency step: ${missing[*]}"
    return 1
  fi
  log "Dependency check passed."
  return 0
}

build_core() {
  log "Building LinSCP core with CXX=$CXX_BIN JOBS=$JOBS..."
  if [[ "$DRY_RUN" == "1" ]]; then
    echo "make -j$JOBS CXX=$CXX_BIN build-only"
    return 0
  fi
  make -j"$JOBS" CXX="$CXX_BIN" build-only
}

run_smokes() {
  log "Running first-run smoke checks..."
  if [[ "$DRY_RUN" == "1" ]]; then
    echo "./linscp --version"
    echo "./linscp version-schema-audit --strict"
    echo "./linscp release-package-audit --strict"
    echo "./linscp --core-status"
    return 0
  fi
  ./linscp --version
  ./linscp version-schema-audit --strict
  ./linscp release-package-audit --strict
  ./linscp --core-status
}

launch_app() {
  if [[ "$DO_LAUNCH" != "1" ]]; then
    log "Launch skipped. Run ./linscp-gui from an Ubuntu desktop when ready."
    return 0
  fi
  chmod +x ./linscp-gui ./run.sh || true
  if [[ "$LAUNCH_MODE" == "cli" ]]; then
    log "Launching CLI status."
    exec ./linscp --core-status
  fi
  if [[ "$LAUNCH_MODE" == "gui" || -n "${DISPLAY:-}" ]]; then
    log "Launching LinSCP GUI."
    exec ./linscp-gui
  fi
  warn "DISPLAY is not set, so a visible GUI cannot open from this shell. Running CLI status instead."
  ./linscp --core-status
  echo
  echo "When Ubuntu desktop is open, run:"
  echo "  cd '$APP_DIR' && ./linscp-gui"
}

log "Working directory: $APP_DIR"
install_ubuntu_packages
if [[ "$DRY_RUN" == "1" ]]; then
  check_tools || true
  if [[ "$DEPS_ONLY" == "1" ]]; then
    log "Dry-run dependency plan complete."
    exit 0
  fi
else
  check_tools || {
    warn "Dependency check failed. Full run log is in ./linscp-build.log when launched through ./build.sh."
    warn "On Ubuntu, try: sudo apt-get update && sudo apt-get install -y --reinstall build-essential g++ make libsqlite3-dev sqlite3 python3 python3-tk openssh-client sshpass curl"
    exit 127
  }
fi
if [[ "$DO_BUILD" == "1" ]]; then
  build_core
fi
if [[ "$DO_TESTS" == "1" ]]; then
  run_smokes
fi
launch_app

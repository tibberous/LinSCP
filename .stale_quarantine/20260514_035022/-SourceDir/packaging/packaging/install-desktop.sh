#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PREFIX="${PREFIX:-$HOME/.local}"
APPDIR="$PREFIX/share/applications"
ICONDIR="$PREFIX/share/icons/hicolor/scalable/apps"
BINDIR="$PREFIX/bin"
mkdir -p "$APPDIR" "$ICONDIR" "$BINDIR"
install -m 0755 "$ROOT/linscp" "$BINDIR/linscp"
install -m 0755 "$ROOT/linscp-gui" "$BINDIR/linscp-gui"
install -m 0644 "$ROOT/packaging/linscp.desktop" "$APPDIR/linscp.desktop"
install -m 0644 "$ROOT/assets/icons/linscp.svg" "$ICONDIR/linscp.svg"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPDIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q "$PREFIX/share/icons/hicolor" >/dev/null 2>&1 || true
fi
echo "LinSCP desktop files installed under $PREFIX"

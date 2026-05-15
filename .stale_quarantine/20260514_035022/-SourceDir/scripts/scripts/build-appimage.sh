#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -x ./linscp ]]; then
  VERSION="$(./linscp --version 2>/dev/null | sed -n 's/^LinSCP core runner //p' | head -n1)"
else
  VERSION="$(sed -n 's/.*LinSCP core runner \([0-9][0-9.]*\).*/\1/p' src/app/AppCore.cpp | head -n1)"
fi
if [[ -z "${VERSION:-}" ]]; then
  echo "appimage-error=could-not-detect-version" >&2
  exit 2
fi

APPDIR="$ROOT/dist/appimage/LinSCP.AppDir"
OUTDIR="$ROOT/dist/appimage"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/icons/hicolor/scalable/apps" \
         "$APPDIR/etc/linscp" \
         "$APPDIR/var/lib/linscp"

install -m 0755 ./linscp "$APPDIR/usr/bin/linscp"
install -m 0755 ./linscp-gui "$APPDIR/usr/bin/linscp-gui"
install -m 0644 packaging/linscp.desktop "$APPDIR/usr/share/applications/linscp.desktop"
install -m 0644 assets/icons/linscp.svg "$APPDIR/usr/share/icons/hicolor/scalable/apps/linscp.svg"
CONFIG_SOURCE="dist/etc/config.ini"
if [[ ! -f "$CONFIG_SOURCE" ]]; then
  CONFIG_SOURCE="config.ini"
fi
install -m 0644 "$CONFIG_SOURCE" "$APPDIR/etc/linscp/config.ini"

ln -sf usr/share/applications/linscp.desktop "$APPDIR/linscp.desktop"
ln -sf usr/share/icons/hicolor/scalable/apps/linscp.svg "$APPDIR/linscp.svg"

cat > "$APPDIR/AppRun" <<'APPRUN'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="$HERE/usr/bin:${PATH:-}"
export LINSCP_APPIMAGE_ROOT="$HERE"
# Keep packaged defaults discoverable, but let user/system config still win.
if [[ -z "${LINSCP_CONFIG_PATH:-}" && -f "$HERE/etc/linscp/config.ini" ]]; then
  export LINSCP_PACKAGED_CONFIG="$HERE/etc/linscp/config.ini"
fi
if [[ "$#" -gt 0 ]]; then
  exec "$HERE/usr/bin/linscp" "$@"
fi
exec "$HERE/usr/bin/linscp-gui"
APPRUN
chmod +x "$APPDIR/AppRun"

# Desktop files inside AppDir should use the AppRun entry point.
sed -i 's#^Exec=.*#Exec=AppRun#' "$APPDIR/usr/share/applications/linscp.desktop"
sed -i 's#^Exec=.*#Exec=AppRun#' "$APPDIR/linscp.desktop"

find "$APPDIR" -type f -print | sort > "$OUTDIR/LinSCP.AppDir.MANIFEST"
(cd "$OUTDIR" && sha256sum LinSCP.AppDir.MANIFEST > LinSCP.AppDir.MANIFEST.sha256)

echo "appimage-version=$VERSION"
echo "appdir=$APPDIR"
echo "appdir-manifest=$OUTDIR/LinSCP.AppDir.MANIFEST"

if [[ "${1:-}" == "--build" ]]; then
  if ! command -v appimagetool >/dev/null 2>&1; then
    echo "appimage-build=skipped-missing-appimagetool"
    echo "install: put AppImageKit appimagetool in PATH, then run make appimage"
    exit 0
  fi
  appimagetool "$APPDIR" "$OUTDIR/LinSCP-$VERSION-x86_64.AppImage"
  chmod +x "$OUTDIR/LinSCP-$VERSION-x86_64.AppImage"
  sha256sum "$OUTDIR/LinSCP-$VERSION-x86_64.AppImage" > "$OUTDIR/LinSCP-$VERSION-x86_64.AppImage.sha256"
  echo "appimage-build=pass"
  echo "appimage=$OUTDIR/LinSCP-$VERSION-x86_64.AppImage"
else
  echo "appimage-prep=pass"
fi

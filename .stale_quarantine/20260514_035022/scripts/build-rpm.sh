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
  echo "rpm-error=could-not-detect-version" >&2
  exit 2
fi

TOP="$ROOT/dist/rpm"
SPECS="$TOP/SPECS"
SOURCES="$TOP/SOURCES"
BUILD="$TOP/BUILD"
RPMS="$TOP/RPMS"
SRPMS="$TOP/SRPMS"
BUILDROOT="$TOP/BUILDROOT"
TARBALL="$SOURCES/linscp-$VERSION.tar.gz"

rm -rf "$TOP"
mkdir -p "$SPECS" "$SOURCES" "$BUILD" "$RPMS" "$SRPMS" "$BUILDROOT"

sed "s/@VERSION@/$VERSION/g" packaging/linscp.spec.in > "$SPECS/linscp.spec"

tar \
  --exclude='./build' \
  --exclude='./dist/rpm' \
  --exclude='./.git' \
  --exclude='./*.zip' \
  --exclude='./__pycache__' \
  --exclude='*/__pycache__' \
  --transform "s#^\.#linscp-$VERSION#" \
  -czf "$TARBALL" .

sha256sum "$TARBALL" > "$SOURCES/linscp-$VERSION.tar.gz.sha256"

echo "rpm-version=$VERSION"
echo "rpm-spec=$SPECS/linscp.spec"
echo "rpm-source=$TARBALL"
echo "rpm-source-sha256=$SOURCES/linscp-$VERSION.tar.gz.sha256"

if [[ "${1:-}" == "--build" ]]; then
  if ! command -v rpmbuild >/dev/null 2>&1; then
    echo "rpm-build=skipped-missing-rpmbuild"
    echo "install: sudo dnf install -y rpm-build desktop-file-utils"
    exit 0
  fi
  rpmbuild --define "_topdir $TOP" -ba "$SPECS/linscp.spec"
  echo "rpm-build=pass"
  find "$RPMS" "$SRPMS" -type f -print | sort
else
  echo "rpm-prep=pass"
fi

#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

: "${CXX:=g++}"
: "${BUILD_DIR:=build}"
OBJ_DIR="$BUILD_DIR/nomake-obj"
CXXFLAGS=(-std=c++17 -Wall -Wextra -Werror -pedantic -Iinclude -pthread)

if ! command -v "$CXX" >/dev/null 2>&1; then
  echo "[LinSCP] Missing $CXX." >&2
  echo "[LinSCP] Fedora install command: sudo dnf install -y gcc-c++" >&2
  exit 127
fi

mkdir -p "$BUILD_DIR" "$OBJ_DIR"

sources=(
  src/core/Compat.cpp
  src/core/Common.cpp
  src/core/Exceptions.cpp
  src/core/Global.cpp
  src/core/Interface.cpp
  src/core/Configuration.cpp
  src/core/Usage.cpp
  src/core/HierarchicalStorage.cpp
  src/core/IniFile.cpp
  src/core/FileInfo.cpp
  src/core/Security.cpp
  src/core/FileOperationProgress.cpp
  src/core/RemoteTokens.cpp
  src/core/RemotePaths.cpp
  src/core/RemoteRights.cpp
  src/core/RemoteFiles.cpp
  src/core/Option.cpp
  src/core/SessionData.cpp
  src/core/Terminal.cpp
  src/core/ProtocolFacade.cpp
  src/core/SftpFileSystem.cpp
  src/core/ScpFileSystem.cpp
  src/core/FtpFileSystem.cpp
  src/core/WebDAVFileSystem.cpp
  src/core/S3FileSystem.cpp
  src/core/Script.cpp
  src/core/Console.cpp
  src/app/AppCore.cpp
  src/app/LinScpCli.cpp
)

objects=()
for src in "${sources[@]}"; do
  obj="$OBJ_DIR/${src//\//__}.o"
  objects+=("$obj")
  if [[ ! -f "$obj" || "$src" -nt "$obj" ]]; then
    echo "[LinSCP] CXX $src"
    "$CXX" "${CXXFLAGS[@]}" -c "$src" -o "$obj"
  fi
done

echo "[LinSCP] LINK ./linscp"
"$CXX" "${CXXFLAGS[@]}" "${objects[@]}" -o "./linscp"
chmod +x "./linscp"
cp -f ./linscp "$BUILD_DIR/linscp-core"
chmod +x "$BUILD_DIR/linscp-core"

echo "[LinSCP] Smoke tests"
./linscp --core-status
./linscp --self-test
./linscp open sftp://demo@example.com --dry-run

echo "[LinSCP] OK: ./linscp"

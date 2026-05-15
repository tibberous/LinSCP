#!/usr/bin/env bash
set -u
cd /work || exit 10
INNER_LOG="/work/.auto_docker_inner.log"
: > "$INNER_LOG"
exec > >(tee -a "$INNER_LOG") 2>&1

echo "[LinSCP Docker] inner-start pwd=$(pwd) build_mode=run"
echo "[LinSCP Docker] user=$(id 2>/dev/null || true)"
echo "[LinSCP Docker] mounted /work contents:"
ls -la

if [[ ! -f ./build.sh ]]; then
  echo "[LinSCP Docker] PROCESS build FAILED! missing=/work/build.sh"
  exec bash -i
fi
chmod +x ./build.sh ./linscp ./linscp-gui 2>/dev/null || true

if [[ "run" == "skip" ]]; then
  echo "[LinSCP Docker] PROCESS build SKIPPED by -NoBuild"
else
  echo "[LinSCP Docker] PROCESS build START command=./build.sh"
  set +e
  ./build.sh
  rc=$?
  set -u
  if [[ "$rc" -eq 0 ]]; then
    echo "[LinSCP Docker] PROCESS build SUCCESS! exit=$rc"
  else
    echo "[LinSCP Docker] PROCESS build FAILED! exit=$rc"
    if [[ -f /work/linscp-build.log ]]; then tail -n 180 /work/linscp-build.log; fi
  fi
fi

echo "[LinSCP Docker] You are now inside Debian bash."
echo "[LinSCP Docker] Next commands: ./linscp --core-status ; ./linscp-gui"
exec bash -i

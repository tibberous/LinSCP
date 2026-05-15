set -u
cd /work
echo "[LinSCP Docker] Mounted /work:"
pwd
ls -la
echo
chmod +x ./build.sh ./run.sh ./linscp ./linscp-gui 2>/dev/null || true
if [ ! -f ./build.sh ]; then
  echo "[LinSCP Docker] PROCESS build FAILED! missing=/work/build.sh"
else
  echo "[LinSCP Docker] PROCESS build START command=./build.sh"
  ./build.sh
  rc=$?
  if [ "$rc" -eq 0 ]; then
    echo "[LinSCP Docker] PROCESS build SUCCESS! exit=$rc"
  else
    echo "[LinSCP Docker] PROCESS build FAILED! exit=$rc"
  fi
fi
echo
echo "[LinSCP Docker] You are now inside the container."
echo "[LinSCP Docker] Next commands:"
echo "  ./linscp-gui"
echo "  ./linscp session-open vps --list --host-key-policy accept-new"
exec bash

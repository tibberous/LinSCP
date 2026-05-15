# LinSCP Docker Auto Deploy / Shell Launcher
#
# Required workflow:
# 1) Find newest usable .zip beside this script or inside SourceDir.
# 2) Reject known-bad handoff zips whose embedded auto.ps1 still uses the broken native copy flow.
# 3) Extract the selected zip to a temp folder using Python.
# 4) Merge extracted project contents into SourceDir.
# 5) Validate build.sh exists at SourceDir root.
# 6) Delete that exact selected zip only after extraction/copy/validation succeeds.
# 7) Write .auto_docker_inner.sh into SourceDir so Docker gets a real shell file.
# 8) Start Docker, run build.sh unless disabled, then either open bash interactively
#    or print exact next commands when output is redirected.
#
# Normal use:
#   cd C:\LinSCP
#   .\auto.ps1
#   .\auto.ps1 *> run.log
#
# Useful tests:
#   .\auto.ps1 -ExtractOnly
#   .\auto.ps1 -NoExtract -NoBuild

param(
    [string]$SourceDir = "C:\LinSCP",
    [string]$Name = "nscp_box",
    [string]$Image = "debian:stable",
    [switch]$NoBuild,
    [switch]$NoRemove,
    [switch]$NoExtract,
    [switch]$KeepZip,
    [switch]$NoTty,
    [switch]$ExtractOnly
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

function Info([string]$m) { Write-Host "[LinSCP Docker] INFO $m" }
function Good([string]$m) { Write-Host "[LinSCP Docker] PROCESS $m SUCCESS!" }
function Bad([string]$m) { Write-Host "[LinSCP Docker] PROCESS $m FAILED!" }
function Warn([string]$m) { Write-Host "[LinSCP Docker] WARNING: $m" }

function Get-ScriptDir {
    if ($PSCommandPath) {
        return (Split-Path -Parent $PSCommandPath)
    }
    return (Get-Location).Path
}

function Resolve-FullPath([string]$PathValue) {
    return [System.IO.Path]::GetFullPath($PathValue)
}

function Test-PythonCandidate {
    param(
        [string]$Exe,
        [string[]]$PrefixArgs
    )

    if ([string]::IsNullOrWhiteSpace($Exe)) { return $null }

    try {
        $allArgs = @()
        if ($PrefixArgs) { $allArgs += $PrefixArgs }
        $allArgs += "--version"
        $output = & $Exe @allArgs 2>&1
        if ($LASTEXITCODE -eq 0) {
            return [pscustomobject]@{ Exe = $Exe; PrefixArgs = $PrefixArgs; Version = ($output -join " ") }
        }
    } catch {
        return $null
    }

    return $null
}

function Find-Python {
    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($env:PYTHON)) {
        $candidates += [pscustomobject]@{ Exe = $env:PYTHON; PrefixArgs = @() }
    }
    $candidates += [pscustomobject]@{ Exe = "py"; PrefixArgs = @("-3") }
    $candidates += [pscustomobject]@{ Exe = "python"; PrefixArgs = @() }
    $candidates += [pscustomobject]@{ Exe = "python3"; PrefixArgs = @() }

    foreach ($candidate in $candidates) {
        $found = Test-PythonCandidate -Exe $candidate.Exe -PrefixArgs $candidate.PrefixArgs
        if ($null -ne $found) { return $found }
    }

    throw "Python was not found. Install Python or set PYTHON to python.exe. This script uses Python for safe zip extraction/copy/delete."
}

function Invoke-PythonExtract {
    param(
        [string]$ResolvedSourceDir,
        [string]$ScriptDir
    )

    if ($NoExtract) {
        Warn "NoExtract enabled. Skipping zip search/extract/delete."
        return
    }

    $python = Find-Python
    Info "Python: $($python.Exe) $($python.PrefixArgs -join ' ') $($python.Version)"

    $helperPath = Join-Path $env:TEMP ("linscp_auto_deploy_" + [guid]::NewGuid().ToString("N") + ".py")

    $helperCode = @'
import argparse
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

PREFIX = "[LinSCP Docker]"
BAD_AUTO_MARKERS = (
    "function " + "Copy-ExtractedContents",
    "Copy-" + "ExtractedContents -ExtractTmp",
    "Robo" + "copy failed with exit code",
)


def info(message):
    print(f"{PREFIX} INFO {message}", flush=True)


def good(message):
    print(f"{PREFIX} PROCESS {message} SUCCESS!", flush=True)


def warn(message):
    print(f"{PREFIX} WARNING: {message}", flush=True)


def fail(message):
    print(f"{PREFIX} PROCESS {message} FAILED!", flush=True)


def is_relative_to(child, parent):
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def collect_zip_candidates(source_dir, script_dir):
    candidates = {}
    for folder in (script_dir, source_dir):
        if not folder or not folder.exists() or not folder.is_dir():
            continue
        for path in folder.glob("*.zip"):
            if path.is_file():
                candidates[str(path.resolve()).lower()] = path
    return sorted(candidates.values(), key=lambda p: p.stat().st_mtime, reverse=True)


def embedded_auto_text(zip_path):
    try:
        with zipfile.ZipFile(zip_path, "r") as archive:
            for name in archive.namelist():
                if name.replace("\\", "/").lower().endswith("auto.ps1"):
                    raw = archive.read(name)
                    return raw.decode("utf-8", "replace")
    except Exception as exc:
        warn(f"Skipping unreadable zip {zip_path}: {exc}")
        return None
    return ""


def is_known_bad_zip(zip_path):
    text = embedded_auto_text(zip_path)
    if text is None:
        return True
    lower = text.lower()
    return any(marker.lower() in lower for marker in BAD_AUTO_MARKERS)


def find_latest_usable_zip(source_dir, script_dir):
    candidates = collect_zip_candidates(source_dir, script_dir)
    if not candidates:
        return None

    skipped = []
    for path in candidates:
        if is_known_bad_zip(path):
            skipped.append(path)
            warn(f"Skipping known-bad zip because embedded auto.ps1 still uses the broken native copy flow: {path}")
            continue
        return path

    names = "; ".join(str(p) for p in skipped)
    raise RuntimeError("Only known-bad LinSCP zip(s) were found. Delete them or put the fixed CWV zip in C:\\LinSCP. Skipped: " + names)


def safe_extract_zip(zip_path, extract_tmp):
    with zipfile.ZipFile(zip_path, "r") as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"Zip integrity failed. First bad file: {bad}")
        for member in archive.infolist():
            member_name = member.filename.replace("\\", "/")
            if not member_name or member_name.endswith("/"):
                continue
            target = extract_tmp / member_name
            if not is_relative_to(target, extract_tmp):
                raise RuntimeError(f"Unsafe zip member path: {member.filename}")
        archive.extractall(extract_tmp)


def project_marker_count(path):
    markers = ["build.sh", "run.sh", "Makefile", "linscp", "linscp-gui", "src", "include"]
    return sum(1 for marker in markers if (path / marker).exists())


def is_project_root(path):
    return path.exists() and path.is_dir() and project_marker_count(path) >= 2


def usable_root_items(path):
    ignored = {"__MACOSX", ".DS_Store"}
    return [item for item in path.iterdir() if item.name not in ignored]


def detect_copy_root(extract_tmp):
    if not extract_tmp.exists():
        raise RuntimeError(f"Extract temp folder does not exist after extraction: {extract_tmp}")

    items = usable_root_items(extract_tmp)
    if not items:
        raise RuntimeError(f"Archive extracted but produced no usable files: {extract_tmp}")

    if is_project_root(extract_tmp):
        info(f"Archive has project files at root. Copy root: {extract_tmp}")
        return extract_tmp

    dirs = [item for item in items if item.is_dir()]
    if len(dirs) == 1 and is_project_root(dirs[0]):
        info(f"Archive has one project root folder. Copy root: {dirs[0]}")
        return dirs[0]

    project_dirs = [folder for folder in dirs if is_project_root(folder)]
    if len(project_dirs) == 1:
        info(f"Detected project root folder. Copy root: {project_dirs[0]}")
        return project_dirs[0]

    info(f"No single nested project root detected. Copy root: {extract_tmp}")
    return extract_tmp


def remove_destination_conflict(src, dst):
    if not dst.exists() and not dst.is_symlink():
        return
    if src.is_dir() and not src.is_symlink():
        if dst.is_file() or dst.is_symlink():
            dst.unlink()
    else:
        if dst.is_dir() and not dst.is_symlink():
            shutil.rmtree(dst)


def copy_one(src, dst):
    remove_destination_conflict(src, dst)
    if src.is_dir() and not src.is_symlink():
        shutil.copytree(src, dst, dirs_exist_ok=True, copy_function=shutil.copy2)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def merge_project(copy_root, source_dir):
    source_dir.mkdir(parents=True, exist_ok=True)
    items = usable_root_items(copy_root)
    if not items:
        raise RuntimeError(f"Copy root exists but contains no files: {copy_root}")

    info(f"Python merge copy: {copy_root} -> {source_dir}")

    normal_items = [item for item in items if item.name.lower() != "auto.ps1"]
    auto_items = [item for item in items if item.name.lower() == "auto.ps1"]

    for item in normal_items + auto_items:
        dst = source_dir / item.name
        info(f"Copy: {item} -> {dst}")
        try:
            copy_one(item, dst)
        except PermissionError as exc:
            if item.name.lower() == "auto.ps1":
                pending = source_dir / "auto.ps1.pending"
                shutil.copy2(item, pending)
                warn(f"Could not overwrite running auto.ps1, wrote pending copy instead: {pending}; error={exc}")
            else:
                raise
    good("copy-extracted-files")


def validate_project_root(source_dir):
    required = source_dir / "build.sh"
    if not required.is_file():
        raise RuntimeError(f"Extract/copy did not produce required file at project root: {required}")
    good("validate-project-root")


def write_evidence(source_dir, zip_path, copy_root):
    evidence = source_dir / "AUTO_DEPLOY_LAST.txt"
    text = (
        "LinSCP auto deploy evidence\n"
        f"time={time.strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"zip={zip_path}\n"
        f"copy_root={copy_root}\n"
        f"source_dir={source_dir}\n"
    )
    evidence.write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--script-dir", required=True)
    parser.add_argument("--keep-zip", action="store_true")
    args = parser.parse_args()

    source_dir = Path(args.source_dir).resolve()
    script_dir = Path(args.script_dir).resolve()

    zip_path = find_latest_usable_zip(source_dir, script_dir)
    if zip_path is None:
        warn("No .zip archive found beside this script or in SourceDir. Continuing with existing SourceDir.")
        return 0

    zip_path = zip_path.resolve()
    info(f"Found Zip: {zip_path}")

    extract_tmp = Path(tempfile.mkdtemp(prefix="linscp_extract_"))
    try:
        info(f"Extract Archive: {zip_path} -> {extract_tmp}")
        safe_extract_zip(zip_path, extract_tmp)
        good("extract-archive")

        copy_root = detect_copy_root(extract_tmp)
        merge_project(copy_root, source_dir)
        validate_project_root(source_dir)
        write_evidence(source_dir, zip_path, copy_root)

        if args.keep_zip:
            warn(f"KeepZip enabled. Not deleting: {zip_path}")
        else:
            info(f"Delete Zip: {zip_path}")
            zip_path.unlink()
            good("delete-zip")
        return 0
    finally:
        shutil.rmtree(extract_tmp, ignore_errors=True)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        fail(str(exc))
        raise SystemExit(1)
'@

    try {
        Set-Content -LiteralPath $helperPath -Value $helperCode -Encoding UTF8

        $helperArgs = @()
        if ($python.PrefixArgs) { $helperArgs += $python.PrefixArgs }
        $helperArgs += $helperPath
        $helperArgs += "--source-dir"
        $helperArgs += $ResolvedSourceDir
        $helperArgs += "--script-dir"
        $helperArgs += $ScriptDir
        if ($KeepZip) { $helperArgs += "--keep-zip" }

        & $python.Exe @helperArgs
        $rc = $LASTEXITCODE
        if ($rc -ne 0) {
            throw "Python extract/copy/delete helper exited with code $rc"
        }
    }
    finally {
        if (Test-Path -LiteralPath $helperPath) {
            Remove-Item -LiteralPath $helperPath -Force -ErrorAction SilentlyContinue
        }
    }
}

function Get-InnerScript {
    param(
        [bool]$BuildEnabled,
        [bool]$InteractiveShell
    )

    if (-not $BuildEnabled) {
        if ($InteractiveShell) {
            return @'
set -u
cd /work
echo "[LinSCP Docker] Mounted /work:"
pwd
ls -la
echo
echo "[LinSCP Docker] Build skipped."
echo "[LinSCP Docker] Next commands:"
echo "  ./build.sh"
echo "  ./linscp-gui"
echo "  ./linscp session-open vps --list --host-key-policy accept-new"
exec bash
'@
        }
        return @'
set -u
cd /work
echo "[LinSCP Docker] Mounted /work:"
pwd
ls -la
echo
echo "[LinSCP Docker] Build skipped."
echo "[LinSCP Docker] Next commands:"
echo "  ./build.sh"
echo "  ./linscp-gui"
echo "  ./linscp session-open vps --list --host-key-policy accept-new"
'@
    }

    if ($InteractiveShell) {
        return @'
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
'@
    }

    return @'
set -u
cd /work
echo "[LinSCP Docker] Mounted /work:"
pwd
ls -la
echo
chmod +x ./build.sh ./run.sh ./linscp ./linscp-gui 2>/dev/null || true
if [ ! -f ./build.sh ]; then
  echo "[LinSCP Docker] PROCESS build FAILED! missing=/work/build.sh"
  exit 2
fi
echo "[LinSCP Docker] PROCESS build START command=./build.sh"
./build.sh
rc=$?
if [ "$rc" -eq 0 ]; then
  echo "[LinSCP Docker] PROCESS build SUCCESS! exit=$rc"
else
  echo "[LinSCP Docker] PROCESS build FAILED! exit=$rc"
fi
echo
echo "[LinSCP Docker] Next commands:"
echo "  cd C:\LinSCP"
echo "  .\auto.ps1 -NoExtract -NoBuild"
echo "  ./linscp-gui"
echo "  ./linscp session-open vps --list --host-key-policy accept-new"
exit "$rc"
'@
}


function Write-DockerInnerScript {
    param(
        [string]$ResolvedSourceDir,
        [string]$ScriptText
    )

    $innerPath = Join-Path $ResolvedSourceDir ".auto_docker_inner.sh"
    $normalized = $ScriptText -replace "`r`n", "`n"
    $normalized = $normalized -replace "`r", "`n"

    if (-not $normalized.EndsWith("`n")) {
        $normalized = $normalized + "`n"
    }

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($innerPath, $normalized, $utf8NoBom)

    if (-not (Test-Path -LiteralPath $innerPath -PathType Leaf)) {
        throw "Failed to create Docker inner script: $innerPath"
    }

    $readBack = [System.IO.File]::ReadAllText($innerPath)
    if ($readBack -notmatch "\.\/build\.sh") {
        throw "Docker inner script was written without ./build.sh command: $innerPath"
    }

    Info "Docker inner script: $innerPath"
    Good "write-docker-inner-script"
    return $innerPath
}

try {
    $SourceDir = Resolve-FullPath $SourceDir
    $ScriptDir = Resolve-FullPath (Get-ScriptDir)

    Invoke-PythonExtract -ResolvedSourceDir $SourceDir -ScriptDir $ScriptDir

    if ($ExtractOnly) {
        Good "extract-only"
        exit 0
    }

    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker was not found in PATH. Extraction already completed if a zip was found."
    }

    if (-not (Test-Path -LiteralPath $SourceDir -PathType Container)) {
        throw "SourceDir does not exist after extract step: $SourceDir"
    }

    if (-not (Test-Path -LiteralPath (Join-Path $SourceDir "build.sh") -PathType Leaf)) {
        Warn "build.sh was not found in SourceDir root: $SourceDir"
    }

    Info "Container name: $Name"
    Info "Image: $Image"
    Info "Mount: $SourceDir -> /work"

    if (-not $NoRemove) {
        Info "Removing old container if it exists..."
        docker rm -f $Name 2>$null | Out-Null
        Good "docker-rm"
    }

    $redirected = $true
    try { $redirected = [Console]::IsOutputRedirected } catch { $redirected = $true }
    $interactive = (-not $NoTty) -and (-not $redirected)

    if ($interactive) {
        Info "Console output is interactive. Docker will use -it and leave bash open."
    } else {
        Warn "Console output is redirected or NoTty was used. Docker will run without -it and print next commands instead of opening an interactive shell."
    }

    $inner = Get-InnerScript -BuildEnabled:(-not $NoBuild) -InteractiveShell:$interactive
    Start-Sleep -Milliseconds 250
    $innerPath = Write-DockerInnerScript -ResolvedSourceDir $SourceDir -ScriptText $inner

    $dockerArgs = @("run", "--rm")
    if ($interactive) { $dockerArgs += "-it" }
    $dockerArgs += @(
        "--name", $Name,
        "--mount", "type=bind,source=$SourceDir,target=/work",
        "-w", "/work",
        $Image,
        "bash", "/work/.auto_docker_inner.sh"
    )

    Info "Docker command will run bash /work/.auto_docker_inner.sh"
    & docker @dockerArgs
    $rc = $LASTEXITCODE

    if ($rc -eq 0) {
        Good "docker-run"
    } else {
        throw "docker run exited with code $rc"
    }
}
catch {
    Bad $_.Exception.Message
    exit 1
}

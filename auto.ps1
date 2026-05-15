# LinSCP Auto Runner
# Required flow:
#   1) Extract LinSCP_CWV*.zip into C:\LinSCP when present.
#   2) Delete the exact zip that was extracted.
#   3) Run:
#        docker rm -f nscp_box
#        docker run --rm -it --name nscp_box --mount "type=bind,source=C:\LinSCP,target=/work" -w /work debian:stable bash
#   4) Send ./build.sh into that Docker Bash session, then leave an interactive bash shell open.

param(
    [string]$SourceDir = "C:\LinSCP",
    [string]$ZipName = "",
    [string]$Name = "nscp_box",
    [string]$Image = "debian:stable",
    [switch]$NoExtract,
    [switch]$KeepZip,
    [switch]$NoDocker,
    [switch]$NoBuild,
    [string]$DockerDesktopExe = "",
    [int]$DockerStartTimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"

function NowIso { (Get-Date).ToString("yyyy-MM-ddTHH:mm:ss") }
function Ensure-Dir([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

$SourceDir = [System.IO.Path]::GetFullPath($SourceDir)
Ensure-Dir $SourceDir
$DebugLog = Join-Path $SourceDir "debug.log"
$RunLog = Join-Path $SourceDir "run.log"
$BuildLog = Join-Path $SourceDir "linscp-build.log"
$InnerDockerLog = Join-Path $SourceDir ".auto_docker_inner.log"
foreach ($logPath in @($DebugLog, $RunLog, $BuildLog, $InnerDockerLog)) {
    Set-Content -LiteralPath $logPath -Value "" -Encoding UTF8
}

function Trace([string]$Level, [string]$Message) {
    $line = "[{0}] [LinSCP Auto] {1} {2}" -f (NowIso), $Level, $Message
    Write-Host $line
    Add-Content -LiteralPath $DebugLog -Value $line -Encoding UTF8
    Add-Content -LiteralPath $RunLog -Value $line -Encoding UTF8
}
function Info([string]$m) { Trace "INFO" $m }
function Good([string]$m) { Trace "PROCESS" "$m SUCCESS!" }
function Warn([string]$m) { Trace "WARN" $m }
function Fail([string]$m) { Trace "PROCESS" "$m FAILED!" }

function Append-ExternalOutput([string]$Prefix, $Lines) {
    foreach ($line in @($Lines)) {
        $text = "{0} {1}" -f $Prefix, $line
        Write-Host $text
        Add-Content -LiteralPath $DebugLog -Value $text -Encoding UTF8
        Add-Content -LiteralPath $RunLog -Value $text -Encoding UTF8
    }
}

function Get-IniSectionBlock([string]$Path, [string]$SectionName) {
    if (-not (Test-Path -LiteralPath $Path)) { return @() }
    $lines = @(Get-Content -LiteralPath $Path -ErrorAction Stop)
    $capture = $false
    $block = New-Object System.Collections.Generic.List[string]
    foreach ($line in $lines) {
        if ($line -match '^\s*\[(.+?)\]\s*$') {
            if ($capture) { break }
            $capture = ($Matches[1].Trim().ToLowerInvariant() -eq $SectionName.ToLowerInvariant())
        }
        if ($capture) { [void]$block.Add($line) }
    }
    return @($block)
}

function Set-IniSectionBlock([string]$Path, [string]$SectionName, [string[]]$Block) {
    if (-not $Block -or $Block.Count -eq 0) { return }
    if (-not (Test-Path -LiteralPath $Path)) {
        Set-Content -LiteralPath $Path -Value ($Block -join [Environment]::NewLine) -Encoding UTF8
        return
    }
    $lines = @(Get-Content -LiteralPath $Path -ErrorAction Stop)
    $out = New-Object System.Collections.Generic.List[string]
    $skipping = $false
    $found = $false
    foreach ($line in $lines) {
        if ($line -match '^\s*\[(.+?)\]\s*$') {
            $name = $Matches[1].Trim()
            if ($name.ToLowerInvariant() -eq $SectionName.ToLowerInvariant()) {
                $found = $true
                $skipping = $true
                foreach ($b in $Block) { [void]$out.Add($b) }
                continue
            }
            if ($skipping) { $skipping = $false }
        }
        if (-not $skipping) { [void]$out.Add($line) }
    }
    if (-not $found) {
        if ($out.Count -gt 0 -and $out[$out.Count - 1].Trim() -ne "") { [void]$out.Add("") }
        foreach ($b in $Block) { [void]$out.Add($b) }
    }
    Set-Content -LiteralPath $Path -Value $out -Encoding UTF8
}


function Get-IniSectionNames([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return @() }
    $names = New-Object System.Collections.Generic.List[string]
    foreach ($line in @(Get-Content -LiteralPath $Path -ErrorAction Stop)) {
        if ($line -match '^\s*\[(.+?)\]\s*$') { [void]$names.Add($Matches[1].Trim()) }
    }
    return @($names)
}

function Get-PreservedConfigSections([string]$Path) {
    $map = @{}
    foreach ($name in @(Get-IniSectionNames -Path $Path)) {
        $low = $name.ToLowerInvariant()
        if (($low -eq 'github') -or ($low -eq 'sessions') -or $low.StartsWith('session:')) {
            $block = @(Get-IniSectionBlock -Path $Path -SectionName $name)
            if ($block.Count -gt 0) { $map[$name] = $block }
        }
    }
    return $map
}

function Restore-PreservedConfigSections([string]$Path, [hashtable]$Sections) {
    if (-not $Sections -or $Sections.Count -eq 0) { return }
    foreach ($name in @($Sections.Keys | Sort-Object)) {
        Set-IniSectionBlock -Path $Path -SectionName $name -Block ([string[]]$Sections[$name])
    }
}

function Move-StalePath([string]$Path, [string]$QuarantineRoot) {
    if (-not (Test-Path -LiteralPath $Path)) { return 0 }
    Ensure-Dir $QuarantineRoot
    $name = Split-Path -Leaf $Path
    $dest = Join-Path $QuarantineRoot $name
    $n = 1
    while (Test-Path -LiteralPath $dest) {
        $dest = Join-Path $QuarantineRoot ("{0}.{1}" -f $name, $n)
        $n++
    }
    Info "quarantine stale wrong-project path $Path -> $dest"
    Move-Item -LiteralPath $Path -Destination $dest -Force
    return 1
}

function Quarantine-StaleRootFiles([string]$Root) {
    $staleNames = @(
        "start.py", "start_full.py", "cutiepy.py", "cutiepy.headless.py", "data.py", "diffstart.py",
        "auto_universal_flatline_v4.ps1", "Microsoft.VisualStudio.Services.VSIXPackage",
        "DebugLog.py", "File.py", "Files.py", "Lifecycle.py", "Localization.py", "PhaseProcess.py",
        "Prompt.spec", "PromptDebuggerContracts.py", "PromptInstaller.iss", "PromptInstaller.nsi", "PromptInstaller.wxs",
        "cutiepy.db", "cutiepy.lastgood.db", "cutiepy_model_catalog.json", "frozen_prompt_entry.py",
        "manifest.xml", "models.py", "prompt_app.py", "runtime_log.py", "verbose.py", "vulture_whitelist.py",
        "pyrightconfig.json", "ruff.toml", "PromptInstaller.wxs", "local_release_md5.txt",
        "languages.py", "build_qt6_msvc.ps1", "pyproject.toml", ".auto-run-state", ".auto-run.log", ".autoload-pids.json", ".autoload-state.json"
    )
    $staleDirs = @(
        "-SourceDir", ".old_zips", "classes", "doctypes", "hooks", "workflows", "workspaces",
        "flags1x1", "flags4x3", "fonts", "generated", "help", "js", "languages", "projectworkspace", "user-help",
        "src/src", "include/include", "tests/tests", "scripts/scripts", "tools/tools", "vendor/vendor", "docs/docs",
        "packaging/packaging", "porting/porting", "logs/logs", "debs/debs", "assets/assets"
    )
    $q = Join-Path $Root (".stale_quarantine\" + (Get-Date).ToString("yyyyMMdd_HHmmss"))
    $moved = 0
    foreach ($name in $staleNames) { $moved += (Move-StalePath -Path (Join-Path $Root $name) -QuarantineRoot $q) }
    foreach ($name in $staleDirs) { $moved += (Move-StalePath -Path (Join-Path $Root $name) -QuarantineRoot $q) }
    if ($moved -eq 0) { Info "stale-root-scan clean root=$Root" } else { Good "quarantine-stale-root-files count=$moved" }
}
function Find-ZipToExtract([string]$Root, [string]$ExactName) {
    if (-not [string]::IsNullOrWhiteSpace($ExactName)) {
        $exact = Join-Path $Root $ExactName
        if (-not (Test-Path -LiteralPath $exact -PathType Leaf)) { throw "Exact zip not found: $exact" }
        return (Get-Item -LiteralPath $exact)
    }
    $zips = @(Get-ChildItem -LiteralPath $Root -Filter "LinSCP_CWV*.zip" -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending)
    if ($zips.Count -lt 1) { return $null }
    return $zips[0]
}

function Copy-TreeItem([string]$Source, [string]$Destination) {
    if (Test-Path -LiteralPath $Source -PathType Container) {
        Ensure-Dir $Destination
        foreach ($child in Get-ChildItem -LiteralPath $Source -Force) {
            Copy-TreeItem -Source $child.FullName -Destination (Join-Path $Destination $child.Name)
        }
    } else {
        $parent = Split-Path -Parent $Destination
        Ensure-Dir $parent
        Copy-Item -LiteralPath $Source -Destination $Destination -Force
    }
}

function Select-ExtractRoot([string]$TempRoot) {
    $items = @(Get-ChildItem -LiteralPath $TempRoot -Force)
    if ($items.Count -eq 1 -and $items[0].PSIsContainer) {
        $nested = $items[0].FullName
        if ((Test-Path -LiteralPath (Join-Path $nested "build.sh")) -or (Test-Path -LiteralPath (Join-Path $nested "auto.ps1"))) { return $nested }
    }
    return $TempRoot
}

function Remove-ZipWithProof([string]$Path) {
    if ($KeepZip) { Warn "KeepZip enabled; not deleting zip=$Path"; return }
    for ($i = 1; $i -le 8; $i++) {
        Info "Delete Zip attempt=$i path=$Path"
        Remove-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
        Start-Sleep -Milliseconds 250
        if (-not (Test-Path -LiteralPath $Path)) { Good "delete-zip path=$Path"; return }
    }
    throw "Zip was extracted but could not be deleted: $Path"
}

function Extract-RepoZip([string]$Root, [string]$ExactName) {
    if ($NoExtract) { Warn "NoExtract enabled; skipping extraction"; return }
    $zip = Find-ZipToExtract -Root $Root -ExactName $ExactName
    if (-not $zip) { Warn "No LinSCP_CWV*.zip found; using existing files"; return }

    $configPath = Join-Path $Root "config.ini"
    $preservedConfigSections = Get-PreservedConfigSections -Path $configPath
    if ($preservedConfigSections.Count -gt 0) { Info "preserve-config-sections count=$($preservedConfigSections.Count) secrets_redacted=Yes" }

    $temp = Join-Path $env:TEMP ("linscp_extract_" + [Guid]::NewGuid().ToString("N"))
    try {
        Ensure-Dir $temp
        Info "Found Zip: $($zip.FullName)"
        Info "Extract Archive: $($zip.FullName) -> $temp"
        Expand-Archive -LiteralPath $zip.FullName -DestinationPath $temp -Force
        Good "extract-archive"

        $copyRoot = Select-ExtractRoot -TempRoot $temp
        Info "Copy root: $copyRoot -> $Root"
        foreach ($item in Get-ChildItem -LiteralPath $copyRoot -Force) {
            Copy-TreeItem -Source $item.FullName -Destination (Join-Path $Root $item.Name)
        }
        Good "copy-extracted-files"

        if ($preservedConfigSections.Count -gt 0) {
            Restore-PreservedConfigSections -Path $configPath -Sections $preservedConfigSections
            Good "restore-config-sections count=$($preservedConfigSections.Count) secrets_redacted=Yes"
        }
        if (-not (Test-Path -LiteralPath (Join-Path $Root "build.sh"))) { throw "build.sh missing after extraction" }
        if (-not (Test-Path -LiteralPath (Join-Path $Root "auto.ps1"))) { throw "auto.ps1 missing after extraction" }
        Quarantine-StaleRootFiles -Root $Root
        Remove-ZipWithProof -Path $zip.FullName
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

function Docker-PathForVolume([string]$Path) {
    $p = ([System.IO.Path]::GetFullPath($Path) -replace '\\','/')
    if ($p -match '^([A-Za-z]):') { return ($Matches[1].ToUpperInvariant() + ':' + $p.Substring(2)) }
    return $p
}

function Append-DockerCommand([string]$Label, [string[]]$ArgList) {
    Info ("COMMAND docker " + ($ArgList -join " "))
    $out = & docker @ArgList 2>&1
    $code = $LASTEXITCODE
    Append-ExternalOutput "[LinSCP Auto][$Label]" $out
    Info "$Label exit=$code"
    return $code
}

function Test-DockerDaemon([switch]$Quiet) {
    $out = & docker info --format '{{.ServerVersion}}' 2>&1
    $code = $LASTEXITCODE
    if (-not $Quiet) {
        Append-ExternalOutput "[LinSCP Auto][docker-info]" $out
        Info "docker-info exit=$code"
    }
    return ($code -eq 0)
}

function Get-DockerDesktopCandidatePaths {
    $items = New-Object System.Collections.Generic.List[string]
    if (-not [string]::IsNullOrWhiteSpace($DockerDesktopExe)) { [void]$items.Add($DockerDesktopExe) }
    if (-not [string]::IsNullOrWhiteSpace($env:ProgramFiles)) { [void]$items.Add((Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe")) }
    if (-not [string]::IsNullOrWhiteSpace(${env:ProgramFiles(x86)})) { [void]$items.Add((Join-Path ${env:ProgramFiles(x86)} "Docker\Docker\Docker Desktop.exe")) }
    if (-not [string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) { [void]$items.Add((Join-Path $env:LOCALAPPDATA "Docker\Docker Desktop.exe")) }
    return @($items | Where-Object { -not [string]::IsNullOrWhiteSpace($_) } | Select-Object -Unique)
}

function Write-DockerDaemonDiagnostics {
    Info "docker-daemon-diagnostic START"
    try { Append-DockerCommand -Label "docker-context-show" -ArgList @('context','show') | Out-Null } catch { Warn "docker context show failed: $($_.Exception.Message)" }
    try { Append-DockerCommand -Label "docker-context-ls" -ArgList @('context','ls') | Out-Null } catch { Warn "docker context ls failed: $($_.Exception.Message)" }
    if (($PSVersionTable.PSEdition -eq 'Desktop') -or $IsWindows -or ($env:OS -eq 'Windows_NT')) {
        foreach ($pipe in @('\\.\pipe\dockerDesktopLinuxEngine', '\\.\pipe\docker_engine')) {
            $exists = $false
            try { $exists = Test-Path -LiteralPath $pipe } catch { $exists = $false }
            Info "docker-pipe path=$pipe exists=$exists"
        }
        try {
            $procs = @(Get-Process -Name 'Docker Desktop','com.docker.backend','dockerd','docker' -ErrorAction SilentlyContinue | Select-Object -First 12)
            if ($procs.Count -eq 0) {
                Warn "docker-process probe found no Docker Desktop/backend processes"
            } else {
                foreach ($proc in $procs) { Info "docker-process name=$($proc.ProcessName) pid=$($proc.Id) started=$($proc.StartTime)" }
            }
        } catch { Warn "docker-process probe failed: $($_.Exception.Message)" }
    }
    Info "docker-daemon-diagnostic DONE"
}

function Start-DockerDesktopIfNeeded {
    if (Test-DockerDaemon -Quiet) { Good "docker-daemon-ready"; return }
    Warn "Docker CLI is installed but the daemon is not reachable yet. Attempting Docker Desktop startup."
    Write-DockerDaemonDiagnostics
    $candidate = $null
    foreach ($path in Get-DockerDesktopCandidatePaths) {
        Info "docker-desktop-candidate path=$path exists=$(Test-Path -LiteralPath $path)"
        if ((Test-Path -LiteralPath $path) -and -not $candidate) { $candidate = $path }
    }
    if ($candidate) {
        try {
            Info "docker-desktop-start path=$candidate"
            Start-Process -FilePath $candidate -WindowStyle Minimized | Out-Null
        } catch {
            Warn "docker-desktop-start failed: $($_.Exception.Message)"
        }
    } else {
        Warn "Docker Desktop executable was not found in the usual paths."
    }

    $deadline = (Get-Date).AddSeconds([Math]::Max(1, $DockerStartTimeoutSeconds))
    $attempt = 0
    while ((Get-Date) -lt $deadline) {
        $attempt++
        Start-Sleep -Seconds 3
        if (Test-DockerDaemon -Quiet) {
            Good "docker-daemon-ready after-start attempts=$attempt"
            return
        }
        Info "docker-daemon-wait attempt=$attempt still-not-ready"
    }
    Write-DockerDaemonDiagnostics
    throw "Docker CLI is installed, but Docker Desktop Linux engine is not reachable. Start Docker Desktop, switch to Linux containers if needed, then rerun auto.ps1."
}

function Run-DockerDiagnostic([string]$VolumeSpec) {
    Info "docker-diagnostic START"
    $diagName = $Name + "_diag"
    & docker rm -f $diagName 2>$null | Out-Null
    $diagScript = 'echo DIAG-START; pwd; ls -la /work; test -f /work/build.sh && echo BUILD-SH-FOUND || echo BUILD-SH-MISSING; bash -n /work/build.sh && echo BUILD-SH-SYNTAX-OK || echo BUILD-SH-SYNTAX-FAILED; echo DIAG-DONE'
    $diagArgs = @('run','--rm','--name',$diagName,'-v',$VolumeSpec,'-w','/work',$Image,'bash','-lc',$diagScript)
    Info ('DIAG COMMAND docker ' + ($diagArgs -join ' '))
    $out = & docker @diagArgs 2>&1
    $code = $LASTEXITCODE
    Append-ExternalOutput "[LinSCP Auto][docker-diagnostic]" $out
    Info "docker-diagnostic exit=$code"
}

function Invoke-DockerRun {
    if ($NoDocker) { Warn "NoDocker enabled; stopping before Docker"; return }
    $docker = Get-Command docker -ErrorAction SilentlyContinue
    if (-not $docker) { throw "Docker was not found in PATH" }
    Info "docker-path=$($docker.Source)"

    $version = & docker --version 2>&1
    Append-ExternalOutput "[LinSCP Auto][docker-version]" $version

    Start-DockerDesktopIfNeeded
    Test-DockerDaemon | Out-Null

    $innerLog = Join-Path $SourceDir ".auto_docker_inner.log"
    Set-Content -LiteralPath $innerLog -Value "" -Encoding UTF8
    $volumeHost = Docker-PathForVolume -Path $SourceDir
    $mountSpec = "type=bind,source=$SourceDir,target=/work"
    $diagVolumeSpec = "$volumeHost`:/work"

    Info "COMMAND docker rm -f $Name"
    & docker rm -f $Name
    $rmCode = $LASTEXITCODE
    Info "docker-rm exit=$rmCode ignored=Yes"

    $interactive = (-not [Console]::IsInputRedirected) -and (-not [Console]::IsOutputRedirected)
    $buildCommand = 'cd /work && : > /work/.auto_docker_inner.log && exec > >(tee -a /work/.auto_docker_inner.log) 2>&1; echo "[LinSCP Docker] opened Debian bash in /work"; pwd; ls -la; if [ ! -f ./build.sh ]; then echo "[LinSCP Docker] PROCESS build FAILED! missing=/work/build.sh"; exec bash -i; fi; chmod +x ./build.sh ./linscp ./linscp-gui 2>/dev/null || true; echo "[LinSCP Docker] SEND ./build.sh"; ./build.sh; rc=$?; if [ $rc -eq 0 ]; then echo "[LinSCP Docker] PROCESS build SUCCESS! exit=$rc"; else echo "[LinSCP Docker] PROCESS build FAILED! exit=$rc"; test -f /work/linscp-build.log && tail -n 180 /work/linscp-build.log; fi; echo "[LinSCP Docker] staying inside Debian bash"; exec bash -i'
    if ($interactive) {
        $dockerArgs = @('run','--rm','-it','--name',$Name,'--mount',$mountSpec,'-w','/work',$Image,'bash','-lc',$buildCommand)
    } else {
        Warn "console is redirected; using -i instead of -it so Docker can still run"
        $dockerArgs = @('run','--rm','-i','--name',$Name,'--mount',$mountSpec,'-w','/work',$Image,'bash','-lc',$buildCommand)
    }

    Info ('COMMAND docker ' + ($dockerArgs -join ' '))
    Info "docker-run START interactive=$interactive mode=open-bash-send-buildsh"
    & docker @dockerArgs
    $runCode = $LASTEXITCODE
    Info "docker-run exit=$runCode"
    if ($runCode -ne 0) {
        $innerLog = Join-Path $SourceDir ".auto_docker_inner.log"
        if ((-not (Test-Path -LiteralPath $innerLog)) -or ((Get-Item -LiteralPath $innerLog).Length -lt 8)) {
            Warn "Docker Bash session did not start or produced no inner log; failure happened before the container could send ./build.sh"
        }
        if (-not (Test-DockerDaemon -Quiet)) {
            Write-DockerDaemonDiagnostics
            throw "docker run failed because the Docker daemon/Linux engine is not reachable anymore"
        }
        Run-DockerDiagnostic -VolumeSpec $diagVolumeSpec
        throw "docker run failed with exit code $runCode"
    }
}

try {
    Info "auto-start source=$SourceDir zipName=$ZipName image=$Image container=$Name"
    Info "powershell-version=$($PSVersionTable.PSVersion) edition=$($PSVersionTable.PSEdition)"
    Info "script-path=$PSCommandPath"
    Quarantine-StaleRootFiles -Root $SourceDir
    Extract-RepoZip -Root $SourceDir -ExactName $ZipName
    Quarantine-StaleRootFiles -Root $SourceDir
    Invoke-DockerRun
    Good "auto-complete"
} catch {
    Fail $_.Exception.Message
    if ($_.ScriptStackTrace) { Trace "ERROR" $_.ScriptStackTrace }
    exit 1
}

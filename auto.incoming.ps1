#requires -version 5.1
<#
Universal FlatLine auto-deploy watcher
- Watches the current project folder for new *.zip handoffs.
- Kills stale project-owned Python/Qt/FlatLine children before deploy/relaunch.
- Extracts zip over the project root, deletes the zip, then launches start.py/main.py.
- Preserves this watcher from being overwritten by old auto.ps1 files bundled in repos.
- R = rerun current app, Q = quit watcher.
#>

[CmdletBinding()]
param(
    [string]$RootPath = "",
    [int]$PollMilliseconds = 500,
    [switch]$NoAutoLaunch,
    [switch]$NoDeleteZip,
    [switch]$AllowSelfUpdate,
    [switch]$KillAllPython,
    [switch]$NoAggressiveUnlock,
    [int]$MaxCopyRetries = 5,
    [switch]$NoProgress
)

$ErrorActionPreference = "Stop"

try { Add-Type -AssemblyName System.IO.Compression.FileSystem -ErrorAction Stop } catch { }

$Script:AutoDeployVersion = "3.1.3-flatline-universal-log-sora"
$Script:Root = if ([string]::IsNullOrWhiteSpace($RootPath)) { (Get-Location).Path } else { (Resolve-Path -LiteralPath $RootPath).Path }
$Script:Root = [System.IO.Path]::GetFullPath($Script:Root).TrimEnd('\','/')
$Script:SelfPath = if ($PSCommandPath) { [System.IO.Path]::GetFullPath($PSCommandPath) } else { Join-Path $Script:Root "auto.ps1" }
$Script:StatePath = Join-Path $Script:Root ".autoload-state.json"
$Script:PidPath = Join-Path $Script:Root ".autoload-pids.json"
$Script:LogPath = Join-Path $Script:Root ".auto-deploy.log"
$Script:DebugLogPath = Join-Path $Script:Root "debug.log"
$Script:LaunchCounter = 0
$Script:CurrentProcInfo = $null
$Script:SessionHasLaunched = $false
$Script:SessionLaunchSignature = ""
$Script:LastTargetExitPid = 0
$Script:LastTargetExitCode = $null
$Script:ProjectIdentityCache = $null

function Initialize-Log {
    try {
        $parent = Split-Path -Parent $Script:LogPath
        if (-not [string]::IsNullOrWhiteSpace($parent) -and -not (Test-Path -LiteralPath $parent -PathType Container)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        Set-Content -LiteralPath $Script:LogPath -Value "" -Encoding UTF8
    } catch {
        Write-Host "WARN: could not reset auto-deploy log: $($_.Exception.Message)"
    }
}

function Write-Log {
    param(
        [string]$Message,
        [string]$Level = "INFO"
    )
    $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $line = "[$stamp] [$Level] $Message"
    try { Write-Host $line } catch { }
    try { Add-Content -LiteralPath $Script:LogPath -Value $line -Encoding UTF8 } catch { }
}

function Normalize-PathText {
    param([object]$Value)
    if ($null -eq $Value) { return '' }
    return ([string]$Value -replace '\\','/').TrimEnd('/')
}

function Test-IsWindows {
    return [System.Runtime.InteropServices.RuntimeInformation]::IsOSPlatform([System.Runtime.InteropServices.OSPlatform]::Windows)
}

function Quote-Argument {
    param([object]$Value)
    $text = if ($null -eq $Value) { '' } else { [string]$Value }
    if ($text.Length -eq 0) { return '""' }
    if ($text -notmatch '[\s"`$&|<>;()]') { return $text }
    return '"' + ($text -replace '(["\\])','\$1') + '"'
}

function Join-Arguments {
    param([object[]]$Arguments)
    return (($Arguments | ForEach-Object { Quote-Argument $_ }) -join ' ')
}

function Get-FileTimeMarker {
    param($Item)
    if (-not $Item) { return "" }
    return $Item.LastWriteTimeUtc.ToString("o")
}

function Load-State {
    if (Test-Path -LiteralPath $Script:StatePath) {
        try {
            $loaded = Get-Content -LiteralPath $Script:StatePath -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
            if ($loaded) {
                return [pscustomobject]@{
                    ZipPath               = [string]($loaded.ZipPath)
                    ZipWriteTime          = [string]($loaded.ZipWriteTime)
                    LastExtractedZipPath  = [string]($loaded.LastExtractedZipPath)
                    LastExtractedZipWrite = [string]($loaded.LastExtractedZipWrite)
                    LastFailedZipPath     = [string]($loaded.LastFailedZipPath)
                    LastFailedZipWrite    = [string]($loaded.LastFailedZipWrite)
                    LastFailedZipError    = [string]($loaded.LastFailedZipError)
                    Version               = [string]($loaded.Version)
                }
            }
        } catch {
            Write-Log "State file unreadable. Resetting. $($_.Exception.Message)" "WARN"
        }
    }
    return [pscustomobject]@{
        ZipPath               = ""
        ZipWriteTime          = ""
        LastExtractedZipPath  = ""
        LastExtractedZipWrite = ""
        LastFailedZipPath     = ""
        LastFailedZipWrite    = ""
        LastFailedZipError    = ""
        Version               = $Script:AutoDeployVersion
    }
}

function Save-State {
    param($State)
    try {
        $State.Version = $Script:AutoDeployVersion
        $State | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $Script:StatePath -Encoding UTF8
    } catch {
        Write-Log "Could not save state: $($_.Exception.Message)" "WARN"
    }
}

function Get-NewestZip {
    return Get-ChildItem -LiteralPath $Script:Root -File -Filter *.zip -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -ne $Script:SelfPath -and $_.Name -notmatch '^auto-deploy-reports.*\.zip$' } |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
}

function Get-RootScript {
    param([string]$Name)
    $path = Join-Path $Script:Root $Name
    if (Test-Path -LiteralPath $path -PathType Leaf) { return Get-Item -LiteralPath $path }
    return $null
}

function Get-NewestRecursiveScript {
    param([string]$Name)
    $skipParts = @('/.git/','/__pycache__/','/.ruff_cache/','/vendor/','/packages/','/debs/','/fonts/','/logs/','/snapshots/')
    return Get-ChildItem -LiteralPath $Script:Root -Recurse -File -Filter $Name -ErrorAction SilentlyContinue |
        Where-Object {
            $norm = Normalize-PathText $_.FullName
            $keep = $true
            foreach ($part in $skipParts) {
                if ($norm.IndexOf($part, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                    $keep = $false
                    break
                }
            }
            $keep
        } |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1
}

function Resolve-LaunchTarget {
    foreach ($name in @('start.py','main.py','app.py')) {
        $rootScript = Get-RootScript -Name $name
        if ($rootScript) {
            return [pscustomobject]@{ Kind = [System.IO.Path]::GetFileNameWithoutExtension($name); File = $rootScript }
        }
    }
    foreach ($name in @('start.py','main.py','app.py')) {
        $nested = Get-NewestRecursiveScript -Name $name
        if ($nested) {
            return [pscustomobject]@{ Kind = [System.IO.Path]::GetFileNameWithoutExtension($name); File = $nested }
        }
    }
    return $null
}

function Get-ProjectIdentity {
    if ($Script:ProjectIdentityCache) { return $Script:ProjectIdentityCache }
    $names = New-Object System.Collections.Generic.List[string]
    $rootName = Split-Path -Leaf $Script:Root
    if (-not [string]::IsNullOrWhiteSpace($rootName)) { $names.Add($rootName) }

    $target = Resolve-LaunchTarget
    if ($target -and $target.File) {
        try {
            $names.Add($target.File.BaseName)
            $names.Add($target.File.Name)
        } catch { }
    }

    $configPath = Join-Path $Script:Root 'config.ini'
    if (Test-Path -LiteralPath $configPath -PathType Leaf) {
        try {
            $section = ''
            foreach ($line in Get-Content -LiteralPath $configPath -ErrorAction Stop) {
                $trimmed = ([string]$line).Trim()
                if ($trimmed -match '^\[([^\]]+)\]') {
                    $section = $Matches[1].Trim().ToLowerInvariant()
                    continue
                }
                if ($trimmed -match '^(application|debugger|project|project_name|window_title|name)\s*=\s*(.+?)\s*$') {
                    $key = $Matches[1].Trim().ToLowerInvariant()
                    $raw = ([string]$Matches[2]).Trim().Trim('"',"'")
                    # Do not read random provider settings like [azure] app_name=Trio.
                    $allowed = ($section -in @('about','app','application','project','flatline','debugger','ui'))
                    if (-not $allowed) { continue }
                    foreach ($piece in ($raw -split '[/|,;]')) {
                        $piece = $piece.Trim()
                        if ($piece.Length -ge 3 -and $piece.Length -le 80) { $names.Add($piece) }
                    }
                }
            }
        } catch { Write-Log "Could not read config identity: $($_.Exception.Message)" "WARN" }
    }

    foreach ($scriptName in @('start.py','main.py','app.py','cutiepy.py','gtp.py','prompt_app.py','flop.py','pyaudioencoder.py')) {
        $script = Join-Path $Script:Root $scriptName
        if (-not (Test-Path -LiteralPath $script -PathType Leaf)) { continue }
        try {
            $text = Get-Content -LiteralPath $script -Raw -ErrorAction Stop
            foreach ($pattern in @(
                'setWindowTitle\(\s*["'']([^"'']+)["'']',
                '(?im)^\s*(APP_NAME|APPLICATION_NAME|PROJECT_NAME|WINDOW_TITLE)\s*=\s*["'']([^"'']+)["'']'
            )) {
                foreach ($m in [regex]::Matches($text, $pattern)) {
                    $value = if ($m.Groups.Count -gt 2) { $m.Groups[2].Value } else { $m.Groups[1].Value }
                    $value = ([string]$value).Trim()
                    if ($value.Length -ge 3 -and $value.Length -le 80) { $names.Add($value) }
                }
            }
        } catch { }
    }

    $unique = @()
    foreach ($n in $names) {
        $clean = ([string]$n).Trim()
        if ($clean.Length -ge 3 -and -not ($unique | Where-Object { $_ -ieq $clean })) { $unique += $clean }
    }
    $Script:ProjectIdentityCache = $unique
    return $unique
}

function Test-CommandLineBelongsToProject {
    param([string]$CommandLine)
    if ([string]::IsNullOrWhiteSpace($CommandLine)) { return $false }
    $cmd = (Normalize-PathText $CommandLine).ToLowerInvariant()
    $rootNorm = (Normalize-PathText $Script:Root).ToLowerInvariant()
    if ($cmd.Contains($rootNorm + '/')) { return $true }
    if ($cmd.Contains($rootNorm)) { return $true }
    return $false
}

function Get-RememberedPids {
    $rows = @()
    if (Test-Path -LiteralPath $Script:PidPath -PathType Leaf) {
        try {
            $loaded = Get-Content -LiteralPath $Script:PidPath -Raw -ErrorAction Stop | ConvertFrom-Json -ErrorAction Stop
            if ($loaded -is [System.Array]) { $rows = @($loaded) }
            elseif ($loaded) { $rows = @($loaded) }
        } catch {
            Write-Log "Remembered PID file unreadable; resetting. $($_.Exception.Message)" "WARN"
            $rows = @()
        }
    }
    return @($rows)
}

function Save-RememberedPids {
    param([object[]]$Rows)
    try {
        @($Rows) | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $Script:PidPath -Encoding UTF8
    } catch { Write-Log "Could not save remembered PIDs: $($_.Exception.Message)" "WARN" }
}

function Add-RememberedPid {
    param(
        [int]$ProcessId,
        [string]$TargetPath
    )
    if ($ProcessId -le 0) { return }
    $rows = @(Get-RememberedPids)
    $filtered = @($rows | Where-Object { [int]($_.ProcessId) -ne $ProcessId })
    $filtered += [pscustomobject]@{
        ProcessId = $ProcessId
        TargetPath = [string]$TargetPath
        Root = [string]$Script:Root
        StartedAt = (Get-Date).ToString('o')
    }
    Save-RememberedPids -Rows $filtered
}

function Remove-RememberedPid {
    param([int]$ProcessId)
    if ($ProcessId -le 0) { return }
    $rows = @(Get-RememberedPids | Where-Object { [int]($_.ProcessId) -ne $ProcessId })
    Save-RememberedPids -Rows $rows
}

function Stop-RememberedPids {
    param([string]$Reason = 'remembered-cleanup')
    $rows = @(Get-RememberedPids)
    if ($rows.Count -eq 0) { return 0 }
    $survivors = @()
    $killed = 0
    foreach ($row in $rows) {
        $pidValue = 0
        try { $pidValue = [int]($row.ProcessId) } catch { $pidValue = 0 }
        if ($pidValue -le 0 -or $pidValue -eq [int]$PID) { continue }
        Write-Log "REMEMBERED-PROCESS:KILL reason=$Reason pid=$pidValue target=$($row.TargetPath)"
        if (Invoke-TaskKillPid -ProcessId $pidValue) { $killed++ }
        else { $survivors += $row }
    }
    Save-RememberedPids -Rows $survivors
    if ($killed -gt 0) { Start-Sleep -Milliseconds 700 }
    return $killed
}

function Get-FileHashSafe {
    param([string]$Path)
    try {
        if (Test-Path -LiteralPath $Path -PathType Leaf) {
            return (Get-FileHash -LiteralPath $Path -Algorithm SHA256 -ErrorAction Stop).Hash
        }
    } catch { }
    return ''
}

function Test-FilesAreIdentical {
    param(
        [string]$Source,
        [string]$Destination
    )
    if (-not (Test-Path -LiteralPath $Source -PathType Leaf)) { return $false }
    if (-not (Test-Path -LiteralPath $Destination -PathType Leaf)) { return $false }
    $srcHash = Get-FileHashSafe -Path $Source
    $dstHash = Get-FileHashSafe -Path $Destination
    return (-not [string]::IsNullOrWhiteSpace($srcHash) -and $srcHash -eq $dstHash)
}

function Test-IsLockedFileError {
    param([string]$Message)
    $msg = [string]$Message
    return ($msg -match 'being used by another process|cannot access the file|access.*denied|used by another process|The process cannot access')
}

function Copy-ToPendingFile {
    param(
        [string]$Source,
        [string]$Destination,
        [string]$RelativePath
    )
    $pending = "$Destination.pending"
    try {
        Copy-Item -LiteralPath $Source -Destination $pending -Force -ErrorAction Stop
        Write-Log "COPY:PENDING relative=$RelativePath pending=$pending" "WARN"
        return $true
    } catch {
        Write-Log "COPY:PENDING-FAILED relative=$RelativePath error=$($_.Exception.Message)" "ERROR"
        return $false
    }
}

function Get-ProjectOwnedProcesses {
    param([switch]$AllPython)
    $currentPid = [int]$PID
    $rows = @{}
    $safeNames = @('python.exe','pythonw.exe','py.exe','node.exe','qtwebengineprocess.exe','powershell.exe','pwsh.exe')

    if (Test-IsWindows) {
        try {
            $processes = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
            foreach ($proc in $processes) {
                $pidValue = if ($null -eq $proc.ProcessId) { 0 } else { [int]$proc.ProcessId }
                if ($pidValue -le 0 -or $pidValue -eq $currentPid) { continue }
                $name = if ($null -eq $proc.Name) { '' } else { [string]$proc.Name }
                $cmd = if ($null -eq $proc.CommandLine) { '' } else { [string]$proc.CommandLine }
                $isPython = $name -match '^(python|pythonw|py)\.exe$'
                $isSafeName = $safeNames -contains $name.ToLowerInvariant()
                $belongs = Test-CommandLineBelongsToProject -CommandLine $cmd
                if (($AllPython -and $isPython) -or ($belongs -and $isSafeName)) {
                    $rows[[string]$pidValue] = [pscustomobject]@{
                        ProcessId = $pidValue
                        Name = $name
                        CommandLine = $cmd
                        Reason = if ($AllPython -and $isPython) { 'all-python' } else { 'project-command-line' }
                    }
                }
            }
        } catch {
            Write-Log "Get-CimInstance process inventory failed: $($_.Exception.Message)" "WARN"
        }

        # Secondary safety net: title-bar match for Python GUI children that may have short command lines.
        try {
            $identities = @(Get-ProjectIdentity)
            if ($identities.Count -gt 0) {
                foreach ($p in @(Get-Process -ErrorAction SilentlyContinue)) {
                    try {
                        $pidValue = [int]$p.Id
                        if ($pidValue -le 0 -or $pidValue -eq $currentPid -or $rows.ContainsKey([string]$pidValue)) { continue }
                        $title = if ($null -eq $p.MainWindowTitle) { '' } else { [string]$p.MainWindowTitle }
                        if ([string]::IsNullOrWhiteSpace($title)) { continue }
                        $pname = ([string]$p.ProcessName).ToLowerInvariant()
                        if ($pname -notin @('python','pythonw','py','qtwebengineprocess')) { continue }
                        foreach ($identity in $identities) {
                            if ($title.IndexOf([string]$identity, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                                $rows[[string]$pidValue] = [pscustomobject]@{
                                    ProcessId = $pidValue
                                    Name = $p.ProcessName + '.exe'
                                    CommandLine = "<title:$title>"
                                    Reason = "project-window-title:$identity"
                                }
                                break
                            }
                        }
                    } catch { }
                }
            }
        } catch { }
    } else {
        try {
            $rootNorm = (Normalize-PathText $Script:Root).ToLowerInvariant()
            $psRows = & ps -eo pid=,comm=,args= 2>$null
            foreach ($line in $psRows) {
                $text = [string]$line
                if ($text -notmatch '^\s*(\d+)\s+(\S+)\s+(.*)$') { continue }
                $pidValue = [int]$Matches[1]
                if ($pidValue -le 0 -or $pidValue -eq $currentPid) { continue }
                $name = [string]$Matches[2]
                $cmd = [string]$Matches[3]
                $isPython = $name -match '^(python|python3|pythonw|py)$'
                $belongs = (Normalize-PathText $cmd).ToLowerInvariant().Contains($rootNorm)
                if (($AllPython -and $isPython) -or ($belongs -and ($isPython -or $name -match '^(node|QtWebEngineProcess|pwsh|powershell)$'))) {
                    $rows[[string]$pidValue] = [pscustomobject]@{ ProcessId=$pidValue; Name=$name; CommandLine=$cmd; Reason=if($AllPython -and $isPython){'all-python'}else{'project-command-line'} }
                }
            }
        } catch {
            Write-Log "ps process inventory failed: $($_.Exception.Message)" "WARN"
        }
    }

    return @($rows.Values | Sort-Object ProcessId)
}

function Invoke-TaskKillPid {
    param([int]$ProcessId)
    if ($ProcessId -le 0 -or $ProcessId -eq [int]$PID) { return $false }
    try {
        if (Test-IsWindows) {
            $output = & taskkill.exe /PID ([string]$ProcessId) /T /F 2>&1
            foreach ($line in $output) { if (-not [string]::IsNullOrWhiteSpace([string]$line)) { Write-Log "TASKKILL pid=$ProcessId $line" } }
            return $LASTEXITCODE -eq 0
        }
        try { & kill -TERM -- -$ProcessId 2>$null } catch { }
        Start-Sleep -Milliseconds 300
        try { & kill -KILL -- -$ProcessId 2>$null } catch { }
        try { & kill -TERM $ProcessId 2>$null } catch { }
        return $true
    } catch {
        Write-Log "taskkill failed pid=${ProcessId}: $($_.Exception.Message)" "WARN"
        return $false
    }
}

function Stop-ProjectOwnedProcesses {
    param(
        [string]$Reason = 'cleanup',
        [switch]$AllPython
    )
    $rows = @(Get-ProjectOwnedProcesses -AllPython:$AllPython)
    if ($rows.Count -eq 0) {
        Write-Log "STALE-PROCESS:NONE reason=$Reason"
        return 0
    }
    $killed = 0
    foreach ($row in $rows) {
        Write-Log "STALE-PROCESS:FOUND reason=$Reason pid=$($row.ProcessId) name=$($row.Name) match=$($row.Reason) command=$($row.CommandLine)"
        if (Invoke-TaskKillPid -ProcessId ([int]$row.ProcessId)) { $killed++ }
    }
    Start-Sleep -Milliseconds 700
    Write-Log "STALE-PROCESS:SUMMARY reason=$Reason found=$($rows.Count) killed=$killed"
    return $killed
}

function Stop-ManagedCurrentProcess {
    param([string]$Reason = 'restart')
    if (-not $Script:CurrentProcInfo -or -not $Script:CurrentProcInfo.Process) { return }
    $proc = $Script:CurrentProcInfo.Process
    try {
        if (-not $proc.HasExited) {
            Write-Log "Stopping managed app pid=$($proc.Id) reason=$Reason"
            [void](Invoke-TaskKillPid -ProcessId ([int]$proc.Id))
        }
    } catch { Write-Log "Managed stop failed: $($_.Exception.Message)" "WARN" }
    try { if ($Script:CurrentProcInfo.StdoutEvent) { Unregister-Event -SourceIdentifier $Script:CurrentProcInfo.StdoutEvent -ErrorAction SilentlyContinue } } catch { }
    try { if ($Script:CurrentProcInfo.StderrEvent) { Unregister-Event -SourceIdentifier $Script:CurrentProcInfo.StderrEvent -ErrorAction SilentlyContinue } } catch { }
    try { Remove-RememberedPid -ProcessId ([int]$proc.Id) } catch { }
    try { $proc.Dispose() } catch { }
    $Script:CurrentProcInfo = $null
}

function Resolve-ZipSourceRoot {
    param([string]$TempRoot)
    $entries = @(Get-ChildItem -LiteralPath $TempRoot -Force -ErrorAction SilentlyContinue)
    if ($entries.Count -eq 1 -and $entries[0].PSIsContainer) {
        Write-Log "Zip has a single wrapper folder. Flattening from: $($entries[0].FullName)"
        return $entries[0].FullName
    }
    return $TempRoot
}

function Test-ProtectedDeployRelativePath {
    param([string]$RelativePath)
    $rel = (Normalize-PathText $RelativePath).TrimStart('/').ToLowerInvariant()
    if ($rel -eq 'auto.ps1' -and -not $AllowSelfUpdate) { return $true }
    if ($rel -eq '.autoload-state.json') { return $true }
    if ($rel -eq '.auto-deploy.log') { return $true }
    if ($rel -like '.auto-deploy-child.*.log') { return $true }
    return $false
}

function Copy-FileWithRetry {
    param(
        [string]$Source,
        [string]$Destination,
        [string]$RelativePath
    )
    $attempt = 0
    $maxAttempts = [Math]::Max(1, [int]$MaxCopyRetries)

    if (Test-FilesAreIdentical -Source $Source -Destination $Destination) {
        Write-Log "COPY:SKIP-IDENTICAL relative=$RelativePath"
        return
    }

    while ($attempt -lt $maxAttempts) {
        $attempt++
        try {
            $destDir = Split-Path -Parent $Destination
            if (-not (Test-Path -LiteralPath $destDir -PathType Container)) {
                New-Item -ItemType Directory -Path $destDir -Force | Out-Null
            }
            Copy-Item -LiteralPath $Source -Destination $Destination -Force -ErrorAction Stop
            Write-Log "COPY:OK relative=$RelativePath"
            return
        } catch {
            $message = $_.Exception.Message
            $isLock = Test-IsLockedFileError -Message $message
            Write-Log "COPY:RETRY attempt=$attempt/$maxAttempts relative=$RelativePath lock=$isLock error=$message" "WARN"

            if (Test-FilesAreIdentical -Source $Source -Destination $Destination) {
                Write-Log "COPY:SKIP-IDENTICAL-AFTER-LOCK relative=$RelativePath"
                return
            }

            Stop-ManagedCurrentProcess -Reason "copy-lock:$RelativePath"
            [void](Stop-RememberedPids -Reason "copy-lock:$RelativePath")
            [void](Stop-ProjectOwnedProcesses -Reason "copy-lock:$RelativePath" -AllPython:$KillAllPython)

            if ($isLock -and -not $NoAggressiveUnlock -and -not $KillAllPython -and $attempt -ge 2) {
                Write-Log "COPY:AGGRESSIVE-UNLOCK relative=$RelativePath killing other Python processes after targeted cleanup failed" "WARN"
                [void](Stop-ProjectOwnedProcesses -Reason "aggressive-copy-lock:$RelativePath" -AllPython)
            }

            Start-Sleep -Milliseconds (350 * $attempt)

            if ($attempt -ge $maxAttempts) {
                if (Test-FilesAreIdentical -Source $Source -Destination $Destination) {
                    Write-Log "COPY:SKIP-IDENTICAL-FINAL relative=$RelativePath"
                    return
                }
                $normRel = (Normalize-PathText $RelativePath).ToLowerInvariant()
                if ($isLock -and ($normRel -like 'fonts/*' -or $normRel -like 'assets/*' -or $normRel -like 'webview/*')) {
                    if (Copy-ToPendingFile -Source $Source -Destination $Destination -RelativePath $RelativePath) { return }
                }
                throw
            }
        }
    }
}

function Copy-TreeOverRoot {
    param(
        [string]$SourceRoot,
        [string]$DestinationRoot,
        [string]$ZipLeaf = 'archive.zip'
    )
    $items = @(Get-ChildItem -LiteralPath $SourceRoot -Recurse -Force -ErrorAction Stop)
    $files = @($items | Where-Object { -not $_.PSIsContainer })
    $total = [Math]::Max(1, $files.Count)
    $index = 0
    foreach ($item in $items) {
        $relative = $item.FullName.Substring($SourceRoot.Length).TrimStart('\','/')
        if ([string]::IsNullOrWhiteSpace($relative)) { continue }
        $dest = Join-Path $DestinationRoot $relative
        if ($item.PSIsContainer) {
            if (-not (Test-Path -LiteralPath $dest -PathType Container)) { New-Item -ItemType Directory -Path $dest -Force | Out-Null }
            continue
        }
        $index++
        if (-not $NoProgress) {
            $pct = [int](($index / $total) * 100)
            Write-Progress -Activity "Deploying $ZipLeaf" -Status $relative -PercentComplete $pct
        }
        if (Test-ProtectedDeployRelativePath -RelativePath $relative) {
            if ((Normalize-PathText $relative).ToLowerInvariant() -eq 'auto.ps1') {
                $incoming = Join-Path $DestinationRoot 'auto.incoming.ps1'
                Copy-FileWithRetry -Source $item.FullName -Destination $incoming -RelativePath 'auto.incoming.ps1'
                Write-Log "SELF-PRESERVE: skipped overwriting running auto.ps1; saved incoming copy as auto.incoming.ps1"
            } else {
                Write-Log "DEPLOY:SKIP protected runtime file $relative"
            }
            continue
        }
        Copy-FileWithRetry -Source $item.FullName -Destination $dest -RelativePath $relative
    }
    if (-not $NoProgress) { Write-Progress -Activity "Deploying $ZipLeaf" -Completed }
}

function Extract-ZipOverRoot {
    param([string]$ZipPath)
    Write-Log "Extracting archive over root: $ZipPath"
    Stop-ManagedCurrentProcess -Reason 'pre-deploy'
    [void](Stop-ProjectOwnedProcesses -Reason 'pre-deploy' -AllPython:$KillAllPython)
    $temp = Join-Path ([System.IO.Path]::GetTempPath()) ("autoload_" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $temp -Force | Out-Null
    try {
        $expanded = $false
        try {
            Expand-Archive -LiteralPath $ZipPath -DestinationPath $temp -Force -ErrorAction Stop
            $expanded = $true
        } catch {
            Write-Log "Expand-Archive failed, trying .NET extraction. $($_.Exception.Message)" "WARN"
        }
        if (-not $expanded) {
            [System.IO.Compression.ZipFile]::ExtractToDirectory($ZipPath, $temp)
        }
        $sourceRoot = Resolve-ZipSourceRoot -TempRoot $temp
        Write-Log "Payload root: $sourceRoot"
        Copy-TreeOverRoot -SourceRoot $sourceRoot -DestinationRoot $Script:Root -ZipLeaf ([System.IO.Path]::GetFileName($ZipPath))
        if (-not $NoDeleteZip) {
            Remove-Item -LiteralPath $ZipPath -Force -ErrorAction Stop
            Write-Log "Extracted and deleted zip: $ZipPath"
        } else {
            Write-Log "Extracted zip without deleting due to -NoDeleteZip: $ZipPath"
        }
    } finally {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Test-PythonCandidate {
    param([string]$FilePath, [string[]]$PrefixArgs)
    try {
        $allArgs = @($PrefixArgs) + @('-c', 'import sys; print(sys.executable)')
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $FilePath
        $psi.Arguments = Join-Arguments $allArgs
        $psi.UseShellExecute = $false
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.CreateNoWindow = $true
        $p = [System.Diagnostics.Process]::Start($psi)
        if (-not $p.WaitForExit(8000)) { try { if (Test-IsWindows) { & taskkill.exe /PID ([string]$p.Id) /T /F 2>$null | Out-Null } else { $p.Kill() } } catch { }; return $false }
        return $p.ExitCode -eq 0
    } catch { return $false }
}

function Get-PythonCommand {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($prefix in @(@('-3.14'), @('-3.13'), @('-3.12'), @('-3'))) {
            if (Test-PythonCandidate -FilePath $py.Source -PrefixArgs $prefix) {
                return [pscustomobject]@{ FilePath = $py.Source; PrefixArgs = $prefix }
            }
        }
    }
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($python -and (Test-PythonCandidate -FilePath $python.Source -PrefixArgs @())) {
        return [pscustomobject]@{ FilePath = $python.Source; PrefixArgs = @() }
    }
    $python3 = Get-Command python3 -ErrorAction SilentlyContinue
    if ($python3 -and (Test-PythonCandidate -FilePath $python3.Source -PrefixArgs @())) {
        return [pscustomobject]@{ FilePath = $python3.Source; PrefixArgs = @() }
    }
    throw "Could not find a working python/py launcher."
}

function New-ChildLogSession {
    $Script:LaunchCounter++
    # v3.1.1: do not create per-launch .auto-deploy-child.* sidecar logs.
    # Child stdout/stderr is mirrored into root debug.log and .auto-deploy.log
    # by Register-ProcessOutput so cleanup does not later generate
    # stale auto-deploy sidecar files.
    try {
        if (-not (Test-Path -LiteralPath $Script:DebugLogPath -PathType Leaf)) {
            New-Item -ItemType File -Path $Script:DebugLogPath -Force | Out-Null
        }
    } catch { }
    return [pscustomobject]@{ Stdout = $Script:DebugLogPath; Stderr = $Script:DebugLogPath }
}

function Register-ProcessOutput {
    param($Process, [string]$SourceIdentifier, [string]$LogPath, [string]$Prefix)
    $messageData = [pscustomobject]@{ LogPath = $LogPath; Prefix = $Prefix; WatcherLog = $Script:LogPath }
    $subscriptionId = "auto.{0}.{1}.{2}" -f $Prefix, $Process.Id, ([guid]::NewGuid().ToString('N'))
    Register-ObjectEvent -InputObject $Process -EventName $SourceIdentifier -SourceIdentifier $subscriptionId -MessageData $messageData -Action {
        $line = $EventArgs.Data
        if ([string]::IsNullOrWhiteSpace($line)) { return }
        $stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
        $msg = "[$stamp] [$($Event.MessageData.Prefix)] $line"
        try { Add-Content -LiteralPath $Event.MessageData.LogPath -Value $msg -Encoding UTF8 } catch { }
        try { Add-Content -LiteralPath $Event.MessageData.WatcherLog -Value $msg -Encoding UTF8 } catch { }
        try { Write-Host $msg } catch { }
    } | Out-Null
    return $subscriptionId
}

function Launch-Script {
    param($Target)
    Stop-ManagedCurrentProcess -Reason 'relaunch'
    [void](Stop-ProjectOwnedProcesses -Reason 'pre-launch' -AllPython:$KillAllPython)

    $py = Get-PythonCommand
    $logs = New-ChildLogSession
    $args = @($py.PrefixArgs) + @($Target.File.FullName)
    $argText = Join-Arguments $args

    Write-Log "Launching $($Target.Kind).py target hidden/no-new-window: $($py.FilePath) $argText"
    Write-Log "Working directory: $($Target.File.DirectoryName)"
    Write-Log "Child stdout/stderr mirrored to debug.log; no .auto-deploy-child sidecar logs are created."

    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $py.FilePath
    $psi.Arguments = $argText
    $psi.WorkingDirectory = $Target.File.DirectoryName
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    $psi.Environment['PYTHONUNBUFFERED'] = '1'
    $psi.Environment['PYTHONIOENCODING'] = 'utf-8'
    $psi.Environment['FLATLINE_AUTO_DEPLOY'] = '1'
    $psi.Environment['FLATLINE_AUTO_DEPLOY_ROOT'] = $Script:Root

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    $proc.EnableRaisingEvents = $true
    if (-not $proc.Start()) { throw "Process did not start." }
    $stdoutSub = Register-ProcessOutput -Process $proc -SourceIdentifier 'OutputDataReceived' -LogPath $logs.Stdout -Prefix 'APP'
    $stderrSub = Register-ProcessOutput -Process $proc -SourceIdentifier 'ErrorDataReceived' -LogPath $logs.Stderr -Prefix 'ERR'
    $proc.BeginOutputReadLine()
    $proc.BeginErrorReadLine()
    $Script:CurrentProcInfo = [pscustomobject]@{ Process = $proc; StdoutEvent = $stdoutSub; StderrEvent = $stderrSub; Logs = $logs; ExitLogged = $false }
    Add-RememberedPid -ProcessId ([int]$proc.Id) -TargetPath $Target.File.FullName
    Write-Log "LAUNCHED pid=$($proc.Id)"
}

function Read-Hotkeys {
    $result = [pscustomobject]@{ Restart = $false; Quit = $false; Kill = $false }
    try {
        while ([Console]::KeyAvailable) {
            $keyInfo = [Console]::ReadKey($true)
            switch ($keyInfo.Key) {
                ([ConsoleKey]::R) { $result.Restart = $true }
                ([ConsoleKey]::Q) { $result.Quit = $true }
                ([ConsoleKey]::K) { $result.Kill = $true }
            }
        }
    } catch { }
    return $result
}

function Update-ManagedExitStatus {
    if (-not $Script:CurrentProcInfo -or -not $Script:CurrentProcInfo.Process) { return }
    $proc = $Script:CurrentProcInfo.Process
    try {
        if ($proc.HasExited -and -not $Script:CurrentProcInfo.ExitLogged) {
            $Script:CurrentProcInfo.ExitLogged = $true
            $Script:LastTargetExitPid = [int]$proc.Id
            $Script:LastTargetExitCode = [int]$proc.ExitCode
            Write-Log "APP:EXIT pid=$($proc.Id) code=$($proc.ExitCode)"
            try { Remove-RememberedPid -ProcessId ([int]$proc.Id) } catch { }
        }
    } catch { }
}

Initialize-Log
$state = Load-State

Write-Log "Universal FlatLine auto-deploy watcher v$Script:AutoDeployVersion started."
Write-Log "Original cwd: $((Get-Location).Path)"
Write-Log "Script path: $Script:SelfPath"
Write-Log "Canonical root: $Script:Root"
Write-Log "R = relaunch app | K = taskkill project children | Q = quit watcher"
Write-Log "Self-preserve auto.ps1: $([bool](-not $AllowSelfUpdate))"
Write-Host ""
[void](Stop-RememberedPids -Reason 'startup-remembered-cleanup')

if ($KillAllPython) {
    Write-Log "PANIC MODE: -KillAllPython is enabled; all other Python processes may be killed." "WARN"
} elseif (-not $NoAggressiveUnlock) {
    Write-Log "Aggressive locked-file unlock is enabled after targeted cleanup fails. Use -NoAggressiveUnlock to disable." "WARN"
}

while ($true) {
    try {
        Update-ManagedExitStatus
        $hotkeys = Read-Hotkeys
        if ($hotkeys.Quit) {
            Write-Log "Quit requested."
            Stop-ManagedCurrentProcess -Reason 'quit'
            [void](Stop-ProjectOwnedProcesses -Reason 'quit-cleanup' -AllPython:$KillAllPython)
            break
        }
        if ($hotkeys.Kill) {
            Write-Log "Manual project taskkill requested."
            Stop-ManagedCurrentProcess -Reason 'manual-kill'
            [void](Stop-ProjectOwnedProcesses -Reason 'manual-kill' -AllPython:$KillAllPython)
        }

        $manualRestart = [bool]$hotkeys.Restart
        if ($manualRestart) { Write-Log "Manual restart requested." }

        $zip = Get-NewestZip
        $zipChanged = $false
        if ($zip) {
            $zipWriteTime = Get-FileTimeMarker -Item $zip
            $isNewerThanLastExtract = $true
            if (-not [string]::IsNullOrWhiteSpace($state.LastExtractedZipWrite)) {
                try {
                    $currentZipTime = [DateTimeOffset]::Parse($zipWriteTime)
                    $lastExtractedTime = [DateTimeOffset]::Parse($state.LastExtractedZipWrite)
                    $isNewerThanLastExtract = ($currentZipTime -gt $lastExtractedTime)
                } catch {
                    $isNewerThanLastExtract = ($state.ZipPath -ne $zip.FullName -or $state.ZipWriteTime -ne $zipWriteTime)
                }
            }
            $sameFailedZip = (-not [string]::IsNullOrWhiteSpace($state.LastFailedZipPath) -and $state.LastFailedZipPath -eq $zip.FullName -and $state.LastFailedZipWrite -eq $zipWriteTime)
            if ($sameFailedZip) {
                Write-Log "Skipping previously failed zip until it changes: $($zip.FullName) last_error=$($state.LastFailedZipError)" "WARN"
            } elseif ($isNewerThanLastExtract -and ($state.ZipPath -ne $zip.FullName -or $state.ZipWriteTime -ne $zipWriteTime -or $state.LastExtractedZipPath -ne $zip.FullName)) {
                try {
                    Extract-ZipOverRoot -ZipPath $zip.FullName
                    $state.ZipPath = $zip.FullName
                    $state.ZipWriteTime = $zipWriteTime
                    $state.LastExtractedZipPath = $zip.FullName
                    $state.LastExtractedZipWrite = $zipWriteTime
                    $state.LastFailedZipPath = ""
                    $state.LastFailedZipWrite = ""
                    $state.LastFailedZipError = ""
                    $zipChanged = $true
                    Save-State $state
                    $Script:ProjectIdentityCache = $null
                } catch {
                    $state.LastFailedZipPath = $zip.FullName
                    $state.LastFailedZipWrite = $zipWriteTime
                    $state.LastFailedZipError = $_.Exception.Message
                    Save-State $state
                    throw
                }
            } elseif (-not $isNewerThanLastExtract) {
                Write-Log "Skipping older zip: $($zip.FullName)"
            }
        }

        $target = Resolve-LaunchTarget
        if (-not $target -or -not $target.File) {
            Write-Log "No start.py/main.py/app.py found yet."
            Start-Sleep -Milliseconds $PollMilliseconds
            continue
        }

        $targetWriteTime = Get-FileTimeMarker -Item $target.File
        $targetSignature = "{0}|{1}|{2}" -f $target.Kind, $target.File.FullName, $targetWriteTime
        $targetChangedThisSession = ($Script:SessionLaunchSignature -ne $targetSignature)

        $shouldLaunch = $false
        if (-not $Script:SessionHasLaunched -and -not $NoAutoLaunch) { $shouldLaunch = $true }
        elseif ($zipChanged -and -not $NoAutoLaunch) { $shouldLaunch = $true }
        elseif ($targetChangedThisSession -and -not $NoAutoLaunch) { $shouldLaunch = $true }
        elseif ($manualRestart) { $shouldLaunch = $true }

        if ($shouldLaunch) {
            Launch-Script -Target $target
            $Script:SessionHasLaunched = $true
            $Script:SessionLaunchSignature = $targetSignature
        }
    } catch {
        Write-Log ("ERROR: " + $_.Exception.Message) "ERROR"
        try { Write-Log ("STACK: " + $_.ScriptStackTrace) "ERROR" } catch { }
        [void](Stop-ProjectOwnedProcesses -Reason 'after-error-cleanup' -AllPython:$KillAllPython)
    }
    Start-Sleep -Milliseconds $PollMilliseconds
}

#!/usr/bin/env python3
"""Static launch-flow checks for Prompt PowerShell auto deployers."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = {
    "auto.ps1": {
        "mode": "deploy",
        "args": "$AutoLaunchArgs = @()",
    },
    "auto_deploy.ps1": {
        "mode": "deploy",
        "args": "$AutoLaunchArgs = @()",
    },
    "auto_run.ps1": {
        "mode": "run",
        "args": "$AutoLaunchArgs = @()",
    },
    "auto_build_exes.ps1": {
        "mode": "build-exes",
        "args": '$AutoLaunchArgs = @("--build", "--offscreen", "--force-rebuild")',
    },
    "auto_build_installers.ps1": {
        "mode": "build-installers",
        "args": '$AutoLaunchArgs = @("--build", "package", "--offscreen", "--force-rebuild")',
    },
}

_ALLOWED_SCOPES = {"env", "script", "global", "local", "private", "using"}
_UNSAFE_VAR_COLON = re.compile(r"(?<!`)(?<!\\)\$([A-Za-z_][A-Za-z0-9_]*):")


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def check_script(path: Path, expected: dict[str, str], errors: list[str]) -> None:
    if not path.exists():
        fail(errors, f"MISSING {path.name}")
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()

    for index, line in enumerate(lines, 1):
        for match in _UNSAFE_VAR_COLON.finditer(line):
            if match.group(1).lower() not in _ALLOWED_SCOPES:
                fail(errors, f"{path.name}:{index}: unsafe PowerShell interpolation {match.group(0)!r}: {line.strip()}")

    if f'$AutoMode = "{expected["mode"]}"' not in text:
        fail(errors, f"{path.name}: expected AutoMode {expected['mode']!r}")
    if expected["args"] not in text:
        fail(errors, f"{path.name}: expected launch args line {expected['args']!r}")
    if "$AutoDescription" not in text:
        fail(errors, f"{path.name}: missing AutoDescription")

    required_fragments = [
        'Get-NewestArchive',
        'Extract-ArchiveOverRoot',
        'Remove-Item $ArchiveFile.FullName -Force',
        'Resolve-LaunchTarget',
        'Join-Path $Root "start.py"',
        '$allArgs += @($TargetFile.FullName)',
        'foreach ($autoArg in $AutoLaunchArgs)',
        'Start-HiddenPythonProcess',
        'UseShellExecute = $false',
        'CreateNoWindow = $true',
        'RedirectStandardOutput = $false',
        'RedirectStandardError = $false',
        'PROMPT_BUILD_MODE',
        'PROMPT_NO_GUI_DURING_BUILD',
    ]
    for fragment in required_fragments:
        if fragment not in text:
            fail(errors, f"{path.name}: missing required fragment {fragment!r}")

    forbidden_fragments = (
        'DataReceivedEventHandler',
        'add_OutputDataReceived',
        'add_ErrorDataReceived',
        'BeginOutputReadLine',
        'BeginErrorReadLine',
        'AutoProcessEventSinks',
    )
    for fragment in forbidden_fragments:
        if fragment in text:
            fail(errors, f"{path.name}: forbidden async PowerShell stream handler fragment {fragment!r}")

    if expected['mode'].startswith('build'):
        for fragment in ('Stop-StalePromptBuildProcesses', 'PROMPT_BUILD_SESSION_ID', 'PROMPT_AUTO_KILL_OLD_BUILDS'):
            if fragment not in text:
                fail(errors, f"{path.name}: missing build overlap guard fragment {fragment!r}")

    if ".json" in text:
        fail(errors, f"{path.name}: still references .json state/log files")
    if '\\\\WindowsApps\\\\python' not in text:
        fail(errors, f"{path.name}: missing WindowsApps python alias guard")


def main() -> int:
    errors: list[str] = []
    for script, expected in SCRIPTS.items():
        check_script(ROOT / script, expected, errors)

    root_noise = sorted(
        path.name
        for path in ROOT.iterdir()
        if path.is_file() and path.suffix.lower() in {".json", ".md", ".txt"}
    )
    if root_noise:
        fail(errors, "root contains JSON/MD/TXT files: " + ", ".join(root_noise))

    if errors:
        print("AUTO_DEPLOYER_CHECK FAILED")
        for error in errors:
            print(" - " + error)
        return 1

    print("AUTO_DEPLOYER_CHECK PASSED")
    print(" - auto_build_exes.ps1 extracts zip, deletes zip, calls start.py --build --offscreen --force-rebuild")
    print(" - auto_build_installers.ps1 extracts zip, deletes zip, calls start.py --build package --offscreen --force-rebuild")
    print(" - auto.ps1 / auto_deploy.ps1 extract zip, delete zip, call start.py")
    print(" - no unsafe $name: interpolation patterns")
    print(" - no forbidden DataReceived PowerShell callbacks")
    print(" - no root JSON/MD/TXT files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

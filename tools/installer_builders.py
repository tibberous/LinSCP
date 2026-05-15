#!/usr/bin/env python3
from __future__ import annotations

import sys as _prompt_sys
from pathlib import Path as _PromptPath
_PROMPT_TOOL_ROOT = _PromptPath(__file__).resolve().parents[1]
if str(_PROMPT_TOOL_ROOT) not in _prompt_sys.path:
    _prompt_sys.path.insert(0, str(_PROMPT_TOOL_ROOT))

import html
import hashlib
import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from tools.installer_tools import InnoSetupInstallerTool, WixInstallerTool


from File import File
from PhaseProcess import PhaseProcess
from DebugLog import DebugLog
DebugLog.install(source='installer_builders.py')
def _log(logger: Callable[[str], None] | None, message: str) -> None:
    if callable(logger):
        logger(message)
    else:
        DebugLog.writeLine(message, level='INSTALLER-BUILDER', source='installer_builders.py', stream='stdout')
        DebugLog._original_print(message, flush=True)


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with File.tracedOpen(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()



def saveExceptionBuilder(exc: BaseException, *, context: str, extra: str = '') -> int:
    try:
        from tools.run_prompt_release import captureException
        return int(captureException(exc, source='installer_builders.py', context=context, handled=True, extra=extra) or 0)
    except Exception:
        try:
            from run_prompt_release import captureException
            return int(captureException(exc, source='installer_builders.py', context=context, handled=True, extra=extra) or 0)
        except Exception as fallback_error:
            try:
                from DebugLog import DebugLog
                return int(DebugLog.saveExceptionFallback(fallback_error, source='installer_builders.py', context=f'{context}:capture-import-failed', handled=True, extra=extra) or 0)
            except Exception:  # swallow-ok: final fallback failed while saving builder exception
                return 0

def _human_size(size: int) -> str:
    value = float(size)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if value < 1024.0 or unit == 'GB':
            return f'{value:.1f}{unit}' if unit != 'B' else f'{int(value)}B'
        value /= 1024.0
    return f'{int(size)}B'


def _success(logger: Callable[[str], None] | None, label: str, path: Path) -> None:
    size = path.stat().st_size
    _log(logger, f'SUCCESS creating {label}: path={path} md5={_md5(path)} bytes={size} human={_human_size(size)}')


def _log_script_with_line_numbers(logger: Callable[[str], None] | None, label: str, path: Path) -> None:
    _log(logger, f'[{label}:SCRIPT:BEGIN] path={path}')
    try:
        text = File.readText(path, encoding='utf-8')
    except Exception as exc:
        saveExceptionBuilder(exc, context='log-script-with-line-numbers', extra=f'label={label} path={path}')
        _log(logger, f'[{label}:SCRIPT:UNREADABLE] path={path} error={type(exc).__name__}: {exc}')
        return
    for index, line in enumerate(text.splitlines(), 1):
        _log(logger, f'[{label}:SCRIPT:{index:04d}] {line}')
    _log(logger, f'[{label}:SCRIPT:END] path={path}')


def _run(command: list[str], cwd: Path, logger: Callable[[str], None] | None, timeout: int = 1200) -> int:
    label = ' '.join(str(part) for part in command[:3])
    safe = ''.join(ch if ch.isalnum() or ch in '._-' else '_' for ch in label).strip('._') or 'installer_builder'
    raw_log = Path(cwd) / 'logs' / f'{safe}.raw.log'
    raw_log.parent.mkdir(parents=True, exist_ok=True)
    if str(os.environ.get('PROMPT_APPEND_BUILDER_RAW_LOG', '') or '').strip().lower() not in {'1', 'true', 'yes', 'on'}:
        File.writeText(raw_log, '', encoding='utf-8')

    def raw(message: str) -> None:
        with File.tracedOpen(raw_log, 'a', encoding='utf-8', errors='replace') as handle:
            handle.write(str(message).rstrip() + '\n')

    _log(logger, '[INSTALLER-BUILDER:RUN] BEGIN ' + ' '.join(str(part) for part in command))
    _log(logger, f'[INSTALLER-BUILDER:RUN] RAW-LOG path={raw_log}')
    raw('[INSTALLER-BUILDER:RUN] BEGIN ' + ' '.join(str(part) for part in command))
    started = __import__('time').monotonic()
    proc = PhaseProcess.popen(command, cwd=str(cwd), text=True, encoding='utf-8', errors='replace', stdout=subprocess.PIPE, stderr=subprocess.STDOUT, phase_name=f'installer-builder:{label}')
    assert proc.stdout is not None
    next_heartbeat = started + 10.0
    recent: list[str] = []
    while True:  # noqa: badcode reviewed detector-style finding
        line = proc.stdout.readline()
        now = __import__('time').monotonic()
        if line:
            text = line.rstrip('\r\n')
            if text.strip():
                recent.append(text)
                if len(recent) > 120:
                    recent.pop(0)
                raw(f'[INSTALLER-BUILDER:RUN] OUT {text}')
                _log(logger, f'[INSTALLER-BUILDER:RUN] OUT {text}')
        elif proc.poll() is not None:
            break
        else:
            __import__('time').sleep(0.25)  # noqa: badcode reviewed detector-style finding
        if now >= next_heartbeat:
            heartbeat = f'[INSTALLER-BUILDER:RUN] HEARTBEAT pid={getattr(proc, "pid", 0)} elapsed={int(now-started)}s command={label}'
            raw(heartbeat)
            _log(logger, heartbeat)
            next_heartbeat = now + 10.0
        if timeout and now - started > timeout:
            proc.kill()
            raw(f'[INSTALLER-BUILDER:RUN] TIMEOUT after={timeout}s command={label}')
            _log(logger, f'[INSTALLER-BUILDER:RUN] TIMEOUT after={timeout}s command={label} raw_log={raw_log}')
            return 124
    rc = int(proc.wait(timeout=5))
    elapsed = int(__import__('time').monotonic()-started)
    raw(f'[INSTALLER-BUILDER:RUN] EXIT code={rc} elapsed={elapsed}s command={label}')
    _log(logger, f'[INSTALLER-BUILDER:RUN] EXIT code={rc} elapsed={elapsed}s command={label} raw_log={raw_log}')
    if rc != 0:
        for item in recent[-80:]:
            _log(logger, f'[INSTALLER-BUILDER:RUN:ERROR-TAIL] {item}')
    return rc

def _inno_safe(value: str) -> str:
    return str(value or '').replace('"', '""')


def _xml(value: str) -> str:
    return html.escape(str(value or ''), quote=True)


def _version4(version: str) -> str:
    parts: list[str] = []
    current = ''
    for ch in str(version or '1.0.0'):
        if ch.isdigit():
            current += ch
        elif current:
            parts.append(current)
            current = ''
    if current:
        parts.append(current)
    while len(parts) < 4:
        parts.append('0')
    return '.'.join(parts[:4])


def write_inno_script(*, root: Path, artifact_dir: Path, output_dir: Path | None = None, source_path: Path | None, metadata: dict[str, str], app_name: str, app_rel: str, icon_path: Path | None = None) -> Path:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    output_dir = Path(output_dir or artifact_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    product = metadata.get('ProductName', app_name) or app_name
    company = metadata.get('CompanyName', 'AcquisitionInvest LLC') or 'AcquisitionInvest LLC'
    version = _version4(metadata.get('ProductVersion', '1.0.0'))
    if source_path is not None and source_path.exists():
        if source_path.is_file():
            files_line = 'Source: "{}"; DestDir: "{{app}}"; Flags: ignoreversion'.format(_inno_safe(str(source_path)))
        else:
            files_line = 'Source: "{}"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs'.format(_inno_safe(str(source_path / '*')))
    else:
        files_line = '; Source files are added after --build creates the executable bundle.'
    icon_line = 'SetupIconFile={}'.format(_inno_safe(str(icon_path))) if icon_path and icon_path.exists() else ''
    script = '''; Prompt Inno Setup installer generated by start.py --build.
#define MyAppName "{product}"
#define MyAppVersion "{version}"
#define MyAppPublisher "{company}"
#define MyAppExeName "{app_rel}"

[Setup]
AppId={{{{7F665C92-4278-4014-9E36-9EAA2F5F4C10}}}}
AppName={{#MyAppName}}
AppVersion={{#MyAppVersion}}
AppPublisher={{#MyAppPublisher}}
DefaultDirName={{localappdata}}\\Programs\\Prompt
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={outdir}
OutputBaseFilename=PromptSetup-Inno
Compression=lzma
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={{#MyAppName}}
VersionInfoCompany={company}
VersionInfoDescription={description}
VersionInfoProductName={product}
VersionInfoProductVersion={version}
VersionInfoVersion={version}
{icon_line}

[Files]
{files_line}

[Icons]
Name: "{{autoprograms}}\\Prompt"; Filename: "{{app}}\\{{#MyAppExeName}}"
Name: "{{autoprograms}}\\Prompt Uninstall"; Filename: "{{uninstallexe}}"
Name: "{{autodesktop}}\\Prompt"; Filename: "{{app}}\\{{#MyAppExeName}}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Run]
Filename: "{{cmd}}"; Parameters: "/C attrib -R ""{{app}}\\*.*"" /S /D"; Flags: runhidden
'''.format(product=_inno_safe(product), version=_inno_safe(version), company=_inno_safe(company), app_rel=_inno_safe(app_rel.replace('/', '\\')), outdir=_inno_safe(str(output_dir)), description=_inno_safe(metadata.get('FileDescription', 'Prompt installer')), icon_line=icon_line, files_line=files_line)
    path = artifact_dir / 'PromptInstaller.iss'
    File.writeText(path, script, encoding='utf-8')
    return path


def write_wix_source(*, root: Path, artifact_dir: Path, source_path: Path | None, metadata: dict[str, str], app_name: str) -> Path:
    artifact_dir.mkdir(parents=True, exist_ok=True)
    product = metadata.get('ProductName', app_name) or app_name
    company = metadata.get('CompanyName', 'AcquisitionInvest LLC') or 'AcquisitionInvest LLC'
    version = _version4(metadata.get('ProductVersion', '1.0.0'))
    files: list[Path] = []
    if source_path is not None and source_path.exists():
        files = [source_path] if source_path.is_file() else [item for item in sorted(source_path.rglob('*')) if item.is_file()]
    component_lines: list[str] = []
    refs: list[str] = []
    for index, path in enumerate(files, 1):
        cid = f'cmp{index:05d}'
        fid = f'fil{index:05d}'
        component_lines.append(f'          <Component Id="{cid}" Guid="*"><File Id="{fid}" Source="{_xml(str(path))}" Name="{_xml(path.name)}" KeyPath="yes" /></Component>')
        refs.append(f'      <ComponentRef Id="{cid}" />')
    if not component_lines:
        component_lines.append('          <!-- Source files are added after --build creates the executable bundle. -->')
    if not refs:
        refs.append('      <!-- No files available yet. -->')
    source = '''<?xml version="1.0" encoding="UTF-8"?>
<Wix xmlns="http://wixtoolset.org/schemas/v4/wxs">
  <Package Name="{product}" Manufacturer="{company}" Version="{version}" UpgradeCode="7F665C92-4278-4014-9E36-9EAA2F5F4C10" Scope="perUser">
    <MediaTemplate EmbedCab="yes" />
    <StandardDirectory Id="LocalAppDataFolder">
      <Directory Id="ProgramsFolder" Name="Programs">
        <Directory Id="INSTALLFOLDER" Name="Prompt">
{components}
        </Directory>
      </Directory>
    </StandardDirectory>
    <Feature Id="DefaultFeature" Title="Prompt" Level="1">
{refs}
    </Feature>
  </Package>
</Wix>
'''.format(product=_xml(product), company=_xml(company), version=_xml(version), components='\n'.join(component_lines), refs='\n'.join(refs))
    path = artifact_dir / 'PromptInstaller.wxs'
    File.writeText(path, source, encoding='utf-8')
    return path


def build_optional_installers(*, root: Path, artifact_dir: Path, output_dir: Path | None = None, source_path: Path | None, metadata: dict[str, str], app_name: str, app_rel: str, icon_path: Path | None, dry_run: bool, logger: Callable[[str], None] | None = None, build_wix: bool = True) -> dict[str, str]:
    results: dict[str, str] = {}
    output_dir = Path(output_dir or artifact_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    _log(logger, f'[INSTALLER-BUILDER] BEGIN script_dir={artifact_dir} output_dir={output_dir} source_path={source_path}')
    inno_script = write_inno_script(root=root, artifact_dir=artifact_dir, output_dir=output_dir, source_path=source_path, metadata=metadata, app_name=app_name, app_rel=app_rel, icon_path=icon_path)
    wix_source = write_wix_source(root=root, artifact_dir=artifact_dir, source_path=source_path, metadata=metadata, app_name=app_name) if build_wix else None
    results['inno_script'] = str(inno_script)
    if wix_source is not None:
        results['wix_source'] = str(wix_source)
    results['inno_output'] = str(output_dir / 'PromptSetup-Inno.exe')
    if build_wix:
        results['wix_output'] = str(output_dir / 'PromptSetup-WiX.msi')
    _log(logger, f'[INSTALLER-BUILDER] INNO OUTPUT EXE path={output_dir / "PromptSetup-Inno.exe"} note=Inno Setup creates setup EXE, not MSI; uninstaller=unins*.exe plus uninstall shortcut')
    if build_wix:
        _log(logger, f'[INSTALLER-BUILDER] WIX OUTPUT MSI path={output_dir / "PromptSetup-WiX.msi"} uninstaller=Windows Installer registered product uninstall')

    iscc = InnoSetupInstallerTool(root, logger=logger, dry_run=dry_run).ensure_installed()
    inno_out = output_dir / 'PromptSetup-Inno.exe'
    _log(logger, f'Now creating {inno_out} from {inno_script}...')
    if iscc and not dry_run:
        rc = _run([iscc, str(inno_script)], root, logger)
        results['inno_rc'] = str(rc)
        if rc != 0:
            _log(logger, f'[INSTALLER-BUILDER:INNO:FAILED] exit_code={rc} script={inno_script}')
            _log_script_with_line_numbers(logger, 'INNO', inno_script)
            raise RuntimeError(f'Inno Setup failed with exit code {rc}: {inno_script}')
        if not inno_out.exists():
            raise RuntimeError(f'Inno Setup reported success but output is missing: {inno_out}')
        _success(logger, 'Inno installer', inno_out)
    elif dry_run:
        results['inno_rc'] = 'dry-run'
        _log(logger, f'Dry run: would create {inno_out} from {inno_script}')
    else:
        results['inno_rc'] = 'missing-tool'
        raise RuntimeError('Inno Setup compiler ISCC.exe not found and automatic install did not resolve it; cannot build PromptSetup-Inno.exe. Install with: winget install -e --id JRSoftware.InnoSetup --accept-package-agreements --accept-source-agreements')

    if build_wix:
        wix = WixInstallerTool(root, logger=logger, dry_run=dry_run).ensure_installed()
        wix_out = output_dir / 'PromptSetup-WiX.msi'
        _log(logger, f'Now creating {wix_out} from {wix_source}...')
        if wix and not dry_run:
            rc = _run([wix, 'build', str(wix_source), '-o', str(wix_out)], root, logger)
            results['wix_rc'] = str(rc)
            if rc != 0:
                raise RuntimeError(f'WiX failed with exit code {rc}: {wix_source}')
            if not wix_out.exists():
                raise RuntimeError(f'WiX reported success but output is missing: {wix_out}')
            _success(logger, 'WiX MSI installer', wix_out)
        elif dry_run:
            results['wix_rc'] = 'dry-run'
            _log(logger, f'Dry run: would create {wix_out} from {wix_source}')
        else:
            results['wix_rc'] = 'missing-tool'
            raise RuntimeError('WiX tool wix.exe not found and automatic install did not resolve it; cannot build PromptSetup-WiX.msi. Install .NET SDK 9, then WiX: winget install Microsoft.DotNet.SDK.9 && dotnet tool install --global wix')
    return results

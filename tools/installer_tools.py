#!/usr/bin/env python3
from __future__ import annotations

import sys as _prompt_sys
from pathlib import Path as _PromptPath
_PROMPT_TOOL_ROOT = _PromptPath(__file__).resolve().parents[1]
if str(_PROMPT_TOOL_ROOT) not in _prompt_sys.path:
    _prompt_sys.path.insert(0, str(_PROMPT_TOOL_ROOT))

from File import File
from PhaseProcess import PhaseProcess
from DebugLog import DebugLog
DebugLog.install(source='installer_tools.py')
"""Prompt installer tool discovery/install helpers.

These classes are intentionally build-only helpers. They discover NSIS, Inno
Setup, and WiX, install them on Windows when explicitly asked during --build,
and persist the resolved paths/versions to config.ini so later builds do not
keep guessing.
"""

import configparser
import datetime
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROMPT_VERSION = '1.0.0'
PROMPT_AUTHOR = 'Trenton Tompkins'
PROMPT_CODED_BY = 'ChatGPT'

def saveException(exc: BaseException, *, context: str, extra: str = '') -> int:
    try:
        from tools.run_prompt_release import captureException
        return int(captureException(exc, source='installer_tools.py', context=context, handled=True, extra=extra) or 0)
    except Exception:
        try:
            from run_prompt_release import captureException
            return int(captureException(exc, source='installer_tools.py', context=context, handled=True, extra=extra) or 0)
        except Exception as fallback_error:
            try:
                from DebugLog import DebugLog
                return int(DebugLog.saveExceptionFallback(fallback_error, source='installer_tools.py', context=f'{context}:capture-import-failed', handled=True, extra=extra) or 0)
            except Exception:  # swallow-ok: final fallback failed while saving installer-tool exception
                return 0


def _run(command: list[str], *, cwd: Path | None = None, timeout: int = 900) -> tuple[int, str]:
    output: list[str] = []
    started = time.monotonic()
    label = ' '.join(str(part) for part in command[:3])
    try:
        print(f'[INSTALLER-TOOL:RUN] BEGIN {label}', flush=True)
        proc = PhaseProcess.popen(
            [str(part) for part in command],
            cwd=str(cwd) if cwd else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            phase_name=f'installer-tool:{label}',
        )
        assert proc.stdout is not None
        next_heartbeat = started + 10.0
        while True:  # noqa: badcode reviewed detector-style finding
            line = proc.stdout.readline()
            now = time.monotonic()
            if line:
                text = line.rstrip('\r\n')
                if text.strip():
                    output.append(text)
                    print(f'[INSTALLER-TOOL:RUN] OUT {text}', flush=True)
            elif proc.poll() is not None:
                break
            else:
                time.sleep(0.25)  # noqa: badcode reviewed detector-style finding
            if now >= next_heartbeat:
                print(f'[INSTALLER-TOOL:RUN] HEARTBEAT pid={getattr(proc, "pid", 0)} elapsed={int(now-started)}s command={label}', flush=True)
                next_heartbeat = now + 10.0
            if timeout and now - started > timeout:
                proc.kill()
                return 124, f'timeout after {timeout}s: {label}'
        rc = int(proc.wait(timeout=5))
        print(f'[INSTALLER-TOOL:RUN] EXIT code={rc} elapsed={int(time.monotonic()-started)}s command={label}', flush=True)
        return rc, '\n'.join(output).strip()
    except Exception as exc:
        try:
            from run_prompt_release import captureException
            captureException(exc, source='installer_tools.py', context='InstallerToolBase._run', handled=True)
        except Exception as report_error:
            saveException(report_error, context='installer-tool-run:reporting-failed', extra=f'original={type(exc).__name__}: {exc}')
        return 127, f'{type(exc).__name__}: {exc}'


def _first_version(text: str) -> str:
    match = re.search(r'\b(\d+(?:\.\d+){1,3}(?:[-+a-zA-Z0-9.]*)?)\b', str(text or ''))
    return match.group(1) if match else ''


class InstallerToolBase:
    key = 'tool'
    display_name = 'Installer Tool'
    executable_names: tuple[str, ...] = ()
    winget_id = ''
    direct_download_url = ''
    direct_download_filename = ''
    silent_args: tuple[str, ...] = ()
    version_args: tuple[str, ...] = ('--version',)

    def __init__(self, root: Path, *, logger=None, run_command=None, dry_run: bool = False):
        self.root = Path(root).resolve()  # noqa: nonconform
        self.config_path = self.root / 'config.ini'  # noqa: nonconform
        self.cache_dir = self.root / 'tools' / 'installer_cache'  # noqa: nonconform
        self.logger = logger or (lambda message: print(message, flush=True))  # noqa: nonconform
        self.run_command = run_command  # noqa: nonconform
        self.dry_run = bool(dry_run)  # noqa: nonconform
        self.path = ''
        self.version = ''  # noqa: nonconform

    def log(self, message: str) -> None:
        self.logger(f'[INSTALLER-TOOL:{self.key}] {message}')

    def command_candidates(self) -> list[Path]:
        candidates: list[Path] = []
        for name in self.executable_names:
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))
        return candidates + self.platform_candidates()

    def platform_candidates(self) -> list[Path]:
        return []

    def discover(self) -> str:
        seen: set[str] = set()
        for candidate in self.command_candidates():
            key = str(candidate).lower()
            if key in seen:
                continue
            seen.add(key)
            exists = candidate.exists() and candidate.is_file()
            self.log(f'discover candidate exists={exists} path={candidate}')
            if exists:
                self.path = str(candidate.resolve())
                self.version = self.probe_version(self.path)
                self.persist()
                return self.path
        self.path = ''
        self.version = ''
        self.persist()
        return ''

    def probe_version(self, executable: str) -> str:
        if not executable:
            return ''
        rc, text = _run([executable, *self.version_args], cwd=self.root, timeout=60)
        version = _first_version(text)
        self.log(f'version rc={rc} version={version or "unknown"}')
        return version

    def install_commands(self) -> list[list[str]]:
        commands: list[list[str]] = []
        if os.name == 'nt' and self.winget_id:
            commands.append(['winget', 'install', '-e', '--id', self.winget_id, '--accept-package-agreements', '--accept-source-agreements'])
        return commands

    def install_with_direct_download(self) -> bool:
        if os.name != 'nt' or not self.direct_download_url:
            return False
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        filename = self.direct_download_filename or Path(self.direct_download_url.split('?', 1)[0]).name or f'{self.key}-setup.exe'
        target = self.cache_dir / filename
        curl = shutil.which('curl') or shutil.which('curl.exe')
        if not curl:
            self.log('direct download skipped; curl not found')
            return False
        download_cmd = [curl, '-L', '--fail', '--output', str(target), self.direct_download_url]
        self.log('direct download: ' + ' '.join(download_cmd))
        if self.dry_run:
            return False
        rc, text = _run(download_cmd, cwd=self.root, timeout=900)
        self.log(f'direct download rc={rc} output={text[-500:]}')
        if rc != 0 or not target.exists() or target.stat().st_size <= 0:
            return False
        install_cmd = [str(target), *self.silent_args]
        self.log('direct installer: ' + ' '.join(install_cmd))
        rc, text = _run(install_cmd, cwd=self.root, timeout=1200)
        self.log(f'direct installer rc={rc} output={text[-500:]}')
        return rc == 0

    def ensure_installed(self) -> str:
        discovered = self.discover()
        if discovered:
            return discovered
        if os.name != 'nt':
            self.log('install skipped; non-Windows build host')
            return ''
        for command in self.install_commands():
            self.log('install command: ' + ' '.join(command))
            if self.dry_run:
                continue
            rc, text = _run(command, cwd=self.root, timeout=1800)
            self.log(f'install rc={rc} output={text[-800:]}')
            discovered = self.discover()
            if discovered:
                return discovered
        if self.install_with_direct_download():
            return self.discover()
        return ''

    def persist(self) -> None:
        parser = configparser.RawConfigParser()
        if self.config_path.exists():
            parser.read(self.config_path, encoding='utf-8')
        if not parser.has_section('metadata'):
            parser.add_section('metadata')
        parser.set('metadata', 'app_name', 'Prompt')
        parser.set('metadata', 'version', PROMPT_VERSION)
        parser.set('metadata', 'author', PROMPT_AUTHOR)
        parser.set('metadata', 'coded_by', PROMPT_CODED_BY)
        parser.set('metadata', 'last_installer_tool_scan_utc', datetime.datetime.now(datetime.timezone.utc).isoformat())
        if not parser.has_section('installer_tools'):
            parser.add_section('installer_tools')
        parser.set('installer_tools', f'{self.key}_path', str(self.path or ''))
        parser.set('installer_tools', f'{self.key}_version', str(self.version or ''))
        parser.set('installer_tools', f'{self.key}_winget_id', str(self.winget_id or ''))
        parser.set('installer_tools', f'{self.key}_download_url', str(self.direct_download_url or ''))
        with File.tracedOpen(self.config_path, 'w', encoding='utf-8') as handle:
            parser.write(handle)


class NsisInstallerTool(InstallerToolBase):
    key = 'nsis'
    display_name = 'Nullsoft Scriptable Install System'
    executable_names = ('makensis.exe', 'makensis')
    winget_id = 'NSIS.NSIS'
    direct_download_url = 'https://sourceforge.net/projects/nsis/files/NSIS%203/3.12/nsis-3.12-setup.exe/download'
    direct_download_filename = 'nsis-3.12-setup.exe'
    silent_args = ('/S',)
    version_args = ('/VERSION',)

    def platform_candidates(self) -> list[Path]:
        roots = [
            os.environ.get('ProgramFiles', ''),
            os.environ.get('ProgramFiles(x86)', ''),
            os.environ.get('LOCALAPPDATA', ''),
        ]
        out: list[Path] = []
        for root in roots:
            if not root:
                continue
            out.extend([
                Path(root) / 'NSIS' / 'makensis.exe',
                Path(root) / 'Programs' / 'NSIS' / 'makensis.exe',
            ])
        return out


class InnoSetupInstallerTool(InstallerToolBase):
    key = 'inno'
    display_name = 'Inno Setup'
    executable_names = ('ISCC.exe', 'iscc.exe', 'iscc')
    winget_id = 'JRSoftware.InnoSetup'
    direct_download_url = 'https://files.jrsoftware.org/is/6/innosetup-6.7.1.exe'
    direct_download_filename = 'innosetup-6.7.1.exe'
    silent_args = ('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER')
    version_args = ('/?',)

    def platform_candidates(self) -> list[Path]:
        roots = [
            os.environ.get('LOCALAPPDATA', ''),
            os.environ.get('ProgramFiles(x86)', ''),
            os.environ.get('ProgramFiles', ''),
        ]
        out: list[Path] = []
        for root in roots:
            if not root:
                continue
            out.extend([
                Path(root) / 'Programs' / 'Inno Setup 6' / 'ISCC.exe',
                Path(root) / 'Inno Setup 6' / 'ISCC.exe',
                Path(root) / 'Inno Setup 7' / 'ISCC.exe',
            ])
        return out


class Registry:
    """Small Windows Registry reader for installer discovery.

    The public GetKey method is intentionally named the way the build notes
    describe it. It returns a string value or an empty string and never raises,
    so discovery can keep checking PATH, environment variables, registry, and
    common install folders in order.
    """

    HIVE_NAMES = {
        'HKCU': 'HKEY_CURRENT_USER',
        'HKLM': 'HKEY_LOCAL_MACHINE',
        'HKCR': 'HKEY_CLASSES_ROOT',
    }

    def __init__(self, logger=None):
        self.logger = logger or (lambda message: print(message, flush=True))  # noqa: nonconform
        self._winreg = None
        self._hives: dict[str, object] = {}
        self._loaded = False

    def log(self, message: str) -> None:
        self.logger(f'[REGISTRY] {message}')

    def load(self) -> bool:
        if os.name != 'nt':
            return False
        if self._loaded:
            return self._winreg is not None
        self._loaded = True
        try:
            import winreg  # type: ignore[import-not-found]
        except Exception as exc:
            saveException(exc, context='Registry.load:import-winreg')
            self.log(f'IMPORT-FAILED {type(exc).__name__}: {exc}')
            self._winreg = None
            return False
        self._winreg = winreg
        self._hives = {
            'HKCU': winreg.HKEY_CURRENT_USER,
            'HKLM': winreg.HKEY_LOCAL_MACHINE,
            'HKCR': winreg.HKEY_CLASSES_ROOT,
        }
        self.log('READY winreg imported')
        return True

    def hive(self, hive_name: str):
        if not self.load():
            return None
        return self._hives.get(str(hive_name or '').upper())

    def GetKey(self, hive_name: str, subkey: str, value_name: str = '') -> str:
        """Read one registry value.

        Examples:
            Registry().GetKey('HKLM', r'SOFTWARE\\Microsoft\\Windows Installer XML\\3.11', 'InstallRoot')
        """
        winreg = self._winreg
        hive = self.hive(hive_name)
        label = value_name or '(Default)'
        location = f'{str(hive_name).upper()}\\{subkey}'
        if winreg is None or hive is None:
            return ''
        access_masks = [0]
        for mask_name in ('KEY_WOW64_64KEY', 'KEY_WOW64_32KEY'):
            mask = getattr(winreg, mask_name, None)
            if isinstance(mask, int):
                access_masks.append(mask)
        seen_masks: set[int] = set()
        for mask in access_masks:
            if mask in seen_masks:
                continue
            seen_masks.add(mask)
            try:
                with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | mask) as key:
                    value, _kind = winreg.QueryValueEx(key, value_name)
                text = str(value or '').strip()
                if text:
                    self.log(f'GETKEY:OK location={location} value={label} mask={mask} chars={len(text)}')
                    return text
            except FileNotFoundError as exc:
                saveException(exc, context='Registry.GetKey:not-found', extra=f'location={location} value={label} mask={mask}')
                continue
            except OSError as exc:
                saveException(exc, context='Registry.GetKey:os-error', extra=f'location={location} value={label} mask={mask}')
                continue
            except Exception as exc:
                saveException(exc, context='Registry.GetKey:failed', extra=f'location={location} value={label} mask={mask}')
                self.log(f'GETKEY:FAILED location={location} value={label} mask={mask} {type(exc).__name__}: {exc}')
        return ''

    def enum_uninstall_keys(self) -> list[tuple[str, str]]:
        winreg = self._winreg
        if not self.load() or winreg is None:
            return []
        bases = [
            ('HKLM', r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
            ('HKLM', r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
            ('HKCU', r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall'),
            ('HKCU', r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall'),
        ]
        out: list[tuple[str, str]] = []
        for hive_name, base in bases:
            hive = self.hive(hive_name)
            if hive is None:
                continue
            try:
                with winreg.OpenKey(hive, base) as key:
                    index = 0
                    while True:  # noqa: badcode reviewed detector-style finding
                        try:
                            name = str(winreg.EnumKey(key, index))
                            out.append((hive_name, base + '\\' + name))
                            index += 1
                        except OSError as exc:
                            saveException(exc, context='Registry.enum_uninstall_keys:enum-complete', extra=f'hive={hive_name} base={base} index={index}')
                            break
            except Exception as exc:
                saveException(exc, context='Registry.enum_uninstall_keys:base-failed', extra=f'hive={hive_name} base={base}')
                continue
        self.log(f'UNINSTALL:ENUM count={len(out)}')
        return out


class WixInstallerTool(InstallerToolBase):
    key = 'wix'
    display_name = 'WiX Toolset'
    executable_names = ('wix.exe', 'wix')
    winget_id = ''
    direct_download_url = ''
    version_args = ('--version',)

    def __init__(self, root: Path, *, logger=None, run_command=None, dry_run: bool = False):
        super().__init__(root, logger=logger, run_command=run_command, dry_run=dry_run)
        self.registry = Registry(logger=self.logger)  # noqa: nonconform
        self.candle_path = ''  # noqa: nonconform
        self.light_path = ''  # noqa: nonconform
        self.discovery_notes: list[str] = []

    def _add_note(self, message: str) -> None:
        self.discovery_notes.append(message)
        self.log(message)

    def _dedupe_paths(self, candidates: list[Path]) -> list[Path]:
        out: list[Path] = []
        seen: set[str] = set()
        for candidate in candidates:
            try:
                expanded = Path(os.path.expandvars(os.path.expanduser(str(candidate))))
            except Exception as exc:
                saveException(exc, context='WixInstallerTool._dedupe_paths:expand', extra=f'candidate={candidate}')
                expanded = candidate
            key = str(expanded).lower()
            if key and key not in seen:
                seen.add(key)
                out.append(expanded)
        return out

    def command_candidates(self) -> list[Path]:
        candidates: list[Path] = []
        # 1) PATH / executable lookup first.
        for name in ('wix.exe', 'wix'):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))
                self._add_note(f'PATH candidate {name} -> {found}')
        # 2) Explicit environment variables.
        env_names = (
            'WIX_EXE', 'WIX', 'WIX_HOME', 'WIXBIN', 'WIX_BIN',
            'WIX_TOOL_PATH', 'WIXTOOLPATH', 'WIX_INSTALL_ROOT', 'WIXROOT',
        )
        for env_name in env_names:
            raw = os.environ.get(env_name, '').strip()
            if not raw:
                continue
            root = Path(raw.strip('"'))
            self._add_note(f'ENV candidate {env_name}={root}')
            if root.name.lower() in {'wix.exe', 'wix', 'candle.exe', 'candle'}:
                candidates.append(root)
            else:
                candidates.extend([
                    root / 'wix.exe',
                    root / 'bin' / 'wix.exe',
                    root / 'candle.exe',
                    root / 'bin' / 'candle.exe',
                ])
        # 3) .NET global tool shims.
        candidates.extend(self.dotnet_global_tool_candidates())
        # 4) Registry paths and uninstall records.
        candidates.extend(self.registry_wix_candidates())
        # 5) Program Files/common install folders.
        candidates.extend(self.common_wix_candidates())
        return self._dedupe_paths(candidates)

    def dotnet_global_tool_candidates(self) -> list[Path]:
        roots: list[Path] = []
        for env_name in ('USERPROFILE', 'HOME', 'DOTNET_CLI_HOME'):
            raw = os.environ.get(env_name, '').strip()
            if raw:
                roots.append(Path(raw))
        roots.append(Path.home())
        out: list[Path] = []
        for root in roots:
            out.extend([root / '.dotnet' / 'tools' / 'wix.exe', root / '.dotnet' / 'tools' / 'wix'])
        return self._dedupe_paths(out)

    def registry_wix_candidates(self) -> list[Path]:
        out: list[Path] = []
        versions = ['3.14', '3.11', '3.10', '3.9', '3.8', '3.7', '3.6', '3.5', '3.0']
        bases = [
            r'SOFTWARE\Microsoft\Windows Installer XML',
            r'SOFTWARE\WOW6432Node\Microsoft\Windows Installer XML',
        ]
        for hive in ('HKLM', 'HKCU'):
            for base in bases:
                for version in versions:
                    raw = self.registry.GetKey(hive, base + '\\' + version, 'InstallRoot')
                    if raw:
                        root = Path(raw.strip('"'))
                        self._add_note(f'REGISTRY InstallRoot {hive}\\{base}\\{version} -> {root}')
                        out.extend([root / 'wix.exe', root / 'bin' / 'wix.exe', root / 'candle.exe', root / 'bin' / 'candle.exe'])
        # App Paths can point directly to an executable.
        for hive in ('HKLM', 'HKCU'):
            for exe_name in ('wix.exe', 'candle.exe'):
                raw = self.registry.GetKey(hive, rf'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}', '')
                if raw:
                    out.append(Path(raw.strip('"')))
                    self._add_note(f'REGISTRY App Paths {exe_name} -> {raw}')
        # Uninstall records often carry InstallLocation or DisplayIcon.
        for hive, subkey in self.registry.enum_uninstall_keys():
            display = self.registry.GetKey(hive, subkey, 'DisplayName')
            if 'wix toolset' not in display.lower() and 'windows installer xml' not in display.lower():
                continue
            for value_name in ('InstallLocation', 'DisplayIcon'):
                raw = self.registry.GetKey(hive, subkey, value_name)
                if not raw:
                    continue
                cleaned = raw.strip().strip('"')
                # DisplayIcon may be "C:\path\file.exe,0".
                if cleaned.lower().endswith('.exe,0'):
                    cleaned = cleaned[:-2]
                path = Path(cleaned)
                self._add_note(f'REGISTRY uninstall {display} {value_name} -> {path}')
                if path.name.lower() in {'wix.exe', 'candle.exe', 'light.exe'}:
                    out.append(path)
                else:
                    out.extend([path / 'wix.exe', path / 'bin' / 'wix.exe', path / 'candle.exe', path / 'bin' / 'candle.exe'])
        return self._dedupe_paths(out)

    def common_wix_candidates(self) -> list[Path]:
        versions = ['v3.14', 'v3.11', 'v3.10', 'v3.9', 'v3.8', 'v3.7', 'v3.6', 'v3.5']
        roots: list[Path] = []
        for env_name in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
            raw = os.environ.get(env_name, '').strip()
            if raw:
                roots.append(Path(raw))
        roots.extend([Path(r'C:\Program Files (x86)'), Path(r'C:\Program Files')])
        out: list[Path] = []
        for root in roots:
            for version in versions:
                out.extend([
                    root / f'WiX Toolset {version}' / 'bin' / 'wix.exe',
                    root / f'WiX Toolset {version}' / 'bin' / 'candle.exe',
                    root / f'Wix Toolset {version}' / 'bin' / 'wix.exe',
                    root / f'Wix Toolset {version}' / 'bin' / 'candle.exe',
                ])
            out.extend([
                root / 'WiX Toolset' / 'bin' / 'wix.exe',
                root / 'WiX Toolset' / 'bin' / 'candle.exe',
                root / 'Programs' / 'WiX Toolset' / 'bin' / 'wix.exe',
                root / 'Programs' / 'WiX Toolset' / 'bin' / 'candle.exe',
            ])
        return self._dedupe_paths(out)

    def _light_for_candle(self, candle: Path) -> Path:
        return candle.with_name('light.exe' if candle.suffix.lower() == '.exe' else 'light')

    def discover(self) -> str:
        self.discovery_notes = []
        self.candle_path = ''
        self.light_path = ''
        seen: set[str] = set()
        candidates = self.command_candidates()
        # Add old WiX v3 linker/compiler from PATH too.
        for name in ('candle.exe', 'candle'):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))
                self._add_note(f'PATH candidate {name} -> {found}')
        candidates = self._dedupe_paths(candidates)
        for candidate in candidates:
            key = str(candidate).lower()
            if key in seen:
                continue
            seen.add(key)
            exists = candidate.exists() and candidate.is_file()
            self.log(f'discover candidate exists={exists} path={candidate}')
            if not exists:
                continue
            name = candidate.name.lower()
            if name in {'wix.exe', 'wix'}:
                self.path = str(candidate.resolve())
                self.version = self.probe_version(self.path)
                self.persist()
                self.log(f'DISCOVER:SELECT mode=wix-exe path={self.path} version={self.version or "unknown"}')
                return self.path
            if name in {'candle.exe', 'candle'}:
                light = self._light_for_candle(candidate)
                if light.exists() and light.is_file():
                    self.candle_path = str(candidate.resolve())
                    self.light_path = str(light.resolve())
                    self.path = self.candle_path
                    self.version = self.probe_version(self.candle_path)
                    self.persist()
                    self.log(f'DISCOVER:SELECT mode=wix-v3 candle={self.candle_path} light={self.light_path} version={self.version or "unknown"}')
                    return self.path
                self.log(f'discover candle found but light missing candle={candidate} expected_light={light}')
        self.path = ''
        self.version = ''
        self.persist()
        self.log('DISCOVER:FAILED no wix.exe or candle.exe/light.exe pair found')
        return ''

    def probe_version(self, executable: str) -> str:
        if not executable:
            return ''
        exe_name = Path(executable).name.lower()
        args = ('-?',) if exe_name.startswith('candle') or exe_name.startswith('light') else ('--version',)
        rc, text = _run([executable, *args], cwd=self.root, timeout=60)
        version = _first_version(text)
        self.log(f'version rc={rc} exe={executable} version={version or "unknown"}')
        return version

    def dotnet_candidates(self) -> list[str]:
        candidates: list[str] = []
        found = shutil.which('dotnet') or shutil.which('dotnet.exe')
        if found:
            candidates.append(found)
        for root in (os.environ.get('ProgramFiles', ''), os.environ.get('ProgramFiles(x86)', '')):
            if root:
                candidate = Path(root) / 'dotnet' / 'dotnet.exe'
                candidates.append(str(candidate))
        candidates.append('dotnet')
        out: list[str] = []
        seen: set[str] = set()
        for candidate in candidates:
            key = str(candidate).lower()
            if key not in seen:
                seen.add(key)
                out.append(str(candidate))
        return out

    def install_commands(self) -> list[list[str]]:
        commands: list[list[str]] = []
        if os.name == 'nt':
            commands.append(['winget', 'install', 'Microsoft.DotNet.SDK.9', '--accept-package-agreements', '--accept-source-agreements'])
        for dotnet in self.dotnet_candidates():
            commands.append([dotnet, 'tool', 'install', '--global', 'wix'])
        for dotnet in self.dotnet_candidates():
            commands.append([dotnet, 'tool', 'update', '--global', 'wix'])
        return commands

    def ensure_installed(self) -> str:
        discovered = self.discover()
        if discovered:
            return discovered
        self.log('WiX missing after PATH/env/dotnet-tools/registry/common-path scan; attempting .NET SDK 9 + global wix install')
        resolved = super().ensure_installed()
        if resolved:
            return resolved
        details = self.discovery_report()
        raise RuntimeError(
            'WiX tool discovery/install failed. Looked in PATH, WIX_EXE/WIX/WIX_HOME/WIXBIN env vars, '
            '%USERPROFILE%\\.dotnet\\tools, registry InstallRoot/App Paths/uninstall keys, and common Program Files locations. '
            'Install/check with: winget install Microsoft.DotNet.SDK.9 && dotnet tool install --global wix && wix --version.\n' + details
        )

    def discovery_report(self) -> str:
        if not self.discovery_notes:
            return 'WiX discovery notes: none recorded.'
        return 'WiX discovery notes:\n' + '\n'.join('  - ' + note for note in self.discovery_notes[-80:])

    def build_commands(self, wxs: Path, output: Path, work_dir: Path) -> list[tuple[list[str], str]]:
        if self.path and Path(self.path).name.lower() in {'wix.exe', 'wix'}:
            return [([self.path, 'build', str(wxs), '-o', str(output)], 'MSI WiX build')]
        if self.candle_path and self.light_path:
            work_dir.mkdir(parents=True, exist_ok=True)
            wixobj = work_dir / (wxs.stem + '.wixobj')
            return [
                ([self.candle_path, '-nologo', '-out', str(wixobj), str(wxs)], 'MSI WiX v3 candle compile'),
                ([self.light_path, '-nologo', '-out', str(output), str(wixobj)], 'MSI WiX v3 light link'),
            ]
        raise RuntimeError('WiX build command requested before a usable wix.exe or candle.exe/light.exe pair was discovered.\n' + self.discovery_report())


class InstallerToolManager:
    def __init__(self, root: Path, *, logger=None, dry_run: bool = False):
        self.root = Path(root).resolve()  # noqa: nonconform
        self.logger = logger or (lambda message: print(message, flush=True))  # noqa: nonconform
        self.dry_run = bool(dry_run)  # noqa: nonconform
        self.tools = [  # noqa: nonconform
            NsisInstallerTool(self.root, logger=self.logger, dry_run=self.dry_run),
            InnoSetupInstallerTool(self.root, logger=self.logger, dry_run=self.dry_run),
            WixInstallerTool(self.root, logger=self.logger, dry_run=self.dry_run),
        ]

    def discover_all(self) -> dict[str, str]:
        return {tool.key: tool.discover() for tool in self.tools}

    def ensure_all(self) -> dict[str, str]:
        return {tool.key: tool.ensure_installed() for tool in self.tools}


if __name__ == '__main__':
    root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
    manager = InstallerToolManager(root)
    print(manager.discover_all())

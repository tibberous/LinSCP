#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
# GOOD

"""
cutiepy.py — CutiePy Qt runtime and data layer.

This is the current live entrypoint for the desktop application.
start.py bootstraps dependencies and launches this file directly.

Usage:
  python start.py
  python cutiepy.py [SECONDS]

SECONDS is an optional autoprompt interval passed into the CutiePy runtime.
"""

import os, sys
import urllib.parse

_EARLY_ARGV = [str(token or "").strip().lower() for token in list(sys.argv or [])[1:] if str(token or "").strip()]
if any(token in {"--debugger-query-surfaces", "-debugger-query-surfaces", "/debugger-query-surfaces", "debugger-query-surfaces"} for token in _EARLY_ARGV):
    print("heartbeat vardump poll debugger-exec-command debugger-cron-command accepts-proxy")
    raise SystemExit(0)

import json, hashlib, shutil, tempfile, time, math, html, re, traceback, faulthandler, base64, mimetypes, subprocess, queue, datetime, io, zipfile, socket, socketserver, atexit, gc, contextlib
from data import (
    Database,
    SnapshotRecordOrm, MessageRecordOrm, SettingRecordOrm, ModalPositionRecordOrm, FeedbackRecordOrm,
    DebuggerExceptionRecordOrm, DebuggerFaultRecordOrm, DebuggerHeartbeatRecordOrm, DebuggerTrafficRecordOrm,
    ChangeRecordOrm, ModelCatalogRecordOrm, PromptHistoryRecordOrm, PromptRecordOrm, PromptMacroRecordOrm,
    KnowledgeRecordOrm, TaskRecordOrm, ShellCommandRecordOrm, WorkflowRecordOrm, WorkflowStepRecordOrm,
    HelpSearchIndex, SharedCodeEditorPane, BuildEmbeddedKnowledgeSkillRecords, KnowledgeSourceCandidates
)
try:
    from sqlalchemy import func as sa_func, select as sa_select  # type: ignore[import-not-found]
except Exception:
    recordException('classes/_cli.py:38', None)
    sa_func = sa_select = None
import urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, ClassVar
from languages import CutiePyCoreString, CutiePyDictKey
from languages.dictionary import Dictionary, WordNet  # type: ignore[reportMissingImports]

EMPTY_STRING = CutiePyCoreString.EMPTY_STRING

_DICT_ALIAS_NAMES = ('ENABLED', 'SHORTCUT', 'REPLACEMENT', 'TYPE', 'LABEL', 'ROLE', 'SUMMARY', 'KEY', 'VALUE', 'DETAILS', 'CONTENT', 'TEXT', 'PROVIDER', 'NAME', 'ID', 'MESSAGE', 'COLOR', 'PENDING', 'TITLE', 'CALLBACK')
(DICT_ENABLED, DICT_SHORTCUT, DICT_REPLACEMENT, DICT_TYPE, DICT_LABEL, DICT_ROLE, DICT_SUMMARY, DICT_KEY, DICT_VALUE, DICT_DETAILS, DICT_CONTENT, DICT_TEXT, DICT_PROVIDER, DICT_NAME, DICT_ID, DICT_MESSAGE, DICT_COLOR, DICT_PENDING, DICT_TITLE, DICT_CALLBACK) = (getattr(CutiePyDictKey, _name) for _name in _DICT_ALIAS_NAMES)




class Cli:
    CLI_HEADLESS_FLAGS: ClassVar[set[str]] = set()
    CLI_DEBUG_FLAGS: ClassVar[set[str]] = set()
    CLI_MARIA_FLAGS: ClassVar[set[str]] = set()
    CLI_LANGUAGE_FLAGS: ClassVar[set[str]] = set()
    CLI_HELP_FLAGS: ClassVar[set[str]] = set()
    CLI_USAGE_FLAGS: ClassVar[set[str]] = set()
    CLI_ABOUT_FLAGS: ClassVar[set[str]] = set()
    CLI_VERSION_FLAGS: ClassVar[set[str]] = set()
    CLI_DEBUGGER_QUERY_SURFACES_FLAGS: ClassVar[set[str]] = set()
    CLI_DEBUGGER_EXEC_COMMAND_FLAGS: ClassVar[set[str]] = set()
    CLI_DEBUGGER_CRON_COMMAND_FLAGS: ClassVar[set[str]] = set()
    CLI_DEBUGGER_INTERVAL_FLAGS: ClassVar[set[str]] = set()
    CLI_DEBUGGER_COUNT_FLAGS: ClassVar[set[str]] = set()
    CLI_PROXY_FLAGS: ClassVar[set[str]] = set()
    CLI_DEPS_OFF_FLAGS: ClassVar[set[str]] = set()
    CLI_LAUNCHER_PASS_THROUGH_FLAGS: ClassVar[set[str]] = set()
    CLI_MAN_SECTIONS: ClassVar[dict[str, object]] = {}
    CLI_MAN_SECTION_ALIASES: ClassVar[dict[str, str]] = {}
    CLI_FLAG_SPECS: ClassVar[list[object]] = []
    CLI_VALID_ALIASES: ClassVar[set[str]] = set()
    CLI_INFO_ONLY: ClassVar[set[str]] = set()
    QT_INJECTED_CLI_PREFIXES: ClassVar[tuple[str, ...]] = ()
    QT_INJECTED_CLI_FLAGS: ClassVar[set[str]] = set()
    FLATLINE_OFFSCREEN_ACTIVE: ClassVar[bool] = False
    FLATLINE_MANAGED_DISPLAY_ACTIVE: ClassVar[bool] = False
    FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE: ClassVar[bool] = False
    FLATLINE_CAPTURE_ENGINE_NAME: ClassVar[str] = ''
    FLATLINE_BG_ACTIVE: ClassVar[bool] = False
    FLATLINE_BG_COLOR_VALUE: ClassVar[str] = ''
    FLATLINE_BG_ALPHA_VALUE: ClassVar[str] = ''
    FLATLINE_XPRA_ALPHA_CAPABLE: ClassVar[bool] = False
    FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE: ClassVar[bool] = False
    @staticmethod
    def buildCliAliasSet(*names: str, includeQuestion: bool = False) -> set[str]:
        aliases: set[str] = set()
        for rawName in list(names or []):
            name = str(rawName or EMPTY_STRING).strip().lower()
            if not name:
                continue
            aliases.add(name)
            if name == '?':
                aliases.add('/?')
                continue
            aliases.update(prefix + name for prefix in ('/', '-', '--'))
        if includeQuestion:
            aliases.update({'?', '/?'})
        return aliases


    @staticmethod
    def stripCliValueQuotes(value: str) -> str:
        text = str(value or EMPTY_STRING).strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in {'"', "'"}:
            return text[1:-1].strip()
        return text


    @staticmethod
    def normalizedCliTokens(argv=None):
        try:
            tokens = [str(token or EMPTY_STRING) for token in list(argv or sys.argv or [])]
        except Exception:
            recordException('classes/_cli.py:87', None)
            tokens = []
        if tokens and str(Path(tokens[0]).name).lower().endswith('.py'):
            tokens = tokens[1:]
        return [str(token or EMPTY_STRING).strip() for token in tokens if str(token or EMPTY_STRING).strip()]


    @staticmethod
    def cliTokenLooksLikeOption(token: str, knownAliases: set[str] | None = None) -> bool:
        lowered = str(token or EMPTY_STRING).strip().lower()
        if not lowered:
            return False
        aliases = set(knownAliases or set())
        if lowered in aliases:
            return True
        for alias in list(aliases):
            for separator in ('=', ':'):
                if lowered.startswith(alias + separator):
                    return True
        return lowered.startswith('-') or lowered.startswith('/') or lowered == '?'


    @staticmethod
    def readCliOption(argv=None, aliases=None, takesValue: bool = False, knownAliases: set[str] | None = None) -> dict[str, object]:
        tokens = list(normalizedCliTokens(argv))
        aliasSet = {str(alias or EMPTY_STRING).strip().lower() for alias in list(aliases or []) if str(alias or EMPTY_STRING).strip()}
        state = {'present': False, 'value': EMPTY_STRING, 'missing_value': False, 'token': EMPTY_STRING, 'index': -1}
        for index, token in enumerate(tokens):
            lowered = str(token or EMPTY_STRING).strip().lower()
            for alias in list(aliasSet):
                if lowered == alias:
                    state.update({'present': True, 'token': token, 'index': index})
                    if takesValue:
                        if index + 1 < len(tokens) and not cliTokenLooksLikeOption(tokens[index + 1], knownAliases or aliasSet):
                            state['value'] = stripCliValueQuotes(tokens[index + 1])
                        else:
                            state['missing_value'] = True
                    return state
                for separator in ('=', ':'):
                    prefix = alias + separator
                    if lowered.startswith(prefix):
                        valueText = stripCliValueQuotes(token[len(alias) + 1:])
                        state.update({'present': True, 'token': token, 'index': index, 'value': valueText})
                        if takesValue and not valueText:
                            state['missing_value'] = True
                        return state
        return state


    for _emptyFlagName in ('CLI_HEADLESS_FLAGS', 'CLI_DEBUG_FLAGS', 'CLI_MARIA_FLAGS', 'CLI_LANGUAGE_FLAGS', 'CLI_HELP_FLAGS', 'CLI_USAGE_FLAGS', 'CLI_ABOUT_FLAGS', 'CLI_VERSION_FLAGS', 'CLI_DEBUGGER_QUERY_SURFACES_FLAGS', 'CLI_DEBUGGER_EXEC_COMMAND_FLAGS', 'CLI_DEBUGGER_CRON_COMMAND_FLAGS', 'CLI_DEBUGGER_INTERVAL_FLAGS', 'CLI_DEBUGGER_COUNT_FLAGS', 'CLI_PROXY_FLAGS', 'CLI_LAUNCHER_PASS_THROUGH_FLAGS'):
        locals()[_emptyFlagName] = set()

    QT_INJECTED_CLI_PREFIXES = ('-qwindowgeometry', '-geometry', '-qmljsdebugger')
    QT_INJECTED_CLI_FLAGS = {'-qwindowgeometry', '-geometry'}
    CLI_FLAG_SPECS = {}
    CLI_VALID_ALIASES = set()
    CLI_INFO_ONLY = False
    FLATLINE_OFFSCREEN_ACTIVE = False
    FLATLINE_MANAGED_DISPLAY_ACTIVE = False
    FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE = False
    FLATLINE_CAPTURE_ENGINE_NAME = EMPTY_STRING
    FLATLINE_BG_ACTIVE = False
    FLATLINE_BG_COLOR_VALUE = EMPTY_STRING
    FLATLINE_BG_ALPHA_VALUE = EMPTY_STRING
    FLATLINE_XPRA_ALPHA_CAPABLE = False
    FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE = False

    CLI_MAN_SECTIONS = {
        'toc': """CutiePie CLI — Table of Contents

Site: https://www.cutiepy.org

Sections:
  man toc        Show this table of contents
  man usage      Show usage examples
  man commands   Show command / flag reference
  man language   Show language override formats
  man providers  Show provider send shortcuts
  man debugger   Show child debugger transport flags
  man proxy      Show parent proxy routing flags
  man about      Show the about block

Aliases:
  ? /? /help /h man /usage /u
  /a /about
  /v --version ver
""",
        'usage': """CutiePie CLI — usage

Site: https://www.cutiepy.org

  cutiepy.py /help
  cutiepy.py /usage
  cutiepy.py /about
  cutiepy.py /v
  cutiepy.py /l russian
  cutiepy.py lang=Spanish
  cutiepy.py /l rus -g "message"
  cutiepy.py --language "Spanish" -gem "message"
  cutiepy.py /russian -c "message"
  cutiepy.py -g "message"
  cutiepy.py -gtp "message"
  cutiepy.py -gem "message"
  cutiepy.py -c "message"
""",
        'commands': """CutiePie CLI — commands

Site: https://www.cutiepy.org

  ? /? /help /h man /usage /u        Show CLI help / usage
  /a /about                           Print a short about block
  /v --version ver                    Print the current CutiePie version
  --debugger-query-surfaces           Print child debugger surfaces
  --debugger-exec-command CODE        Execute Python code or a .py file path
  --debugger-cron-command CODE        Repeatedly execute Python code or a .py file path
  --proxy 127.0.0.1:6666              Route supported network traffic through parent proxy
""",
        'language': """CutiePie CLI — language override formats

Site: https://www.cutiepy.org

  /l VALUE --language VALUE           Override language for this launch
  language=Russian lang:rus /l rus    Alternate language formats also work
  /english /russian /deutsch          Standalone language aliases also work
""",
        'providers': """CutiePie CLI — provider send shortcuts

Site: https://www.cutiepy.org

  -g -gtp MESSAGE                     Send MESSAGE to ChatGTP and print the response
  -gem MESSAGE                        Send MESSAGE to Gemini and print the response
  -c MESSAGE                          Send MESSAGE to Claude and print the response
""",
        'debugger': """CutiePie CLI — child debugger transport

Site: https://www.cutiepy.org

  --debugger-query-surfaces           Print child debugger surfaces
  --debugger-exec-command CODE        Execute Python code or a .py file path
  --debugger-cron-command CODE        Repeatedly execute Python code or a .py file path
  --debugger-interval SECONDS         Cron interval for repeated execution
  --debugger-count COUNT              Repeat count for cron execution
""",
        'proxy': """CutiePie CLI — parent proxy routing

Site: https://www.cutiepy.org

  --proxy 127.0.0.1:6666              Route supported provider traffic through the Flatline parent proxy
""",
        'about': """AI / CutiePie

Desktop multi-model shell for ChatGTP, Gemini, Claude, and related tooling.
Site: https://www.cutiepy.org
""",
    }

    CLI_MAN_SECTION_ALIASES = {
        'help': 'toc',
        'usage': 'usage',
        'toc': 'toc',
        'table': 'toc',
        'table-of-contents': 'toc',
        'contents': 'toc',
        'commands': 'commands',
        'command': 'commands',
        'language': 'language',
        'languages': 'language',
        'lang': 'language',
        'providers': 'providers',
        'provider': 'providers',
        'models': 'providers',
        'debugger': 'debugger',
        'debug': 'debugger',
        'proxy': 'proxy',
        'about': 'about',
    }

    @staticmethod
    def collectUnknownCliArgs(argv=None) -> list[str]:
        tokens = list(normalizedCliTokens(argv))
        unknown: list[str] = []
        index = 0
        while index < len(tokens):
            token = str(tokens[index] or EMPTY_STRING).strip()
            lowered = token.lower()
            matched = False
            for spec in list(CLI_FLAG_SPECS.values()):
                flags = set(spec.get('flags', set()) or set())
                takes_value = bool(spec.get('takes_value', False))
                if lowered in flags:
                    matched = True
                    if takes_value and (index + 1) < len(tokens) and not cliTokenLooksLikeOption(tokens[index + 1], CLI_VALID_ALIASES):
                        index += 2
                    else:
                        index += 1
                    break
                for flag in flags:
                    for separator in ('=', ':'):
                        if lowered.startswith(flag + separator):
                            matched = True
                            index += 1
                            break
                    if matched:
                        break
                if matched:
                    break
            if not matched:
                flag_name = lowered.split('=', 1)[0].split(':', 1)[0]
                if lowered.startswith('-') or lowered.startswith('/'):
                    qtInjected = flag_name in QT_INJECTED_CLI_FLAGS or any(lowered.startswith(prefix + '=') or lowered.startswith(prefix + ':') for prefix in QT_INJECTED_CLI_PREFIXES)
                    if flag_name not in CLI_VALID_ALIASES and not qtInjected:
                        unknown.append(token)
                index += 1
        return unknown

    @staticmethod
    def cliHasAnyFlag(argv=None, flags=None):
        optionState = readCliOption(argv, flags, takesValue=False, knownAliases=CLI_VALID_ALIASES)
        return bool(optionState.get('present'))

    @staticmethod
    def cliManSectionName(tokens=None) -> str:
        raw_tokens = [str(value or EMPTY_STRING).strip() for value in list(tokens or []) if str(value or EMPTY_STRING).strip()]
        normalized = [token.lower() for token in raw_tokens]
        for index, token in enumerate(normalized):
            if token in {'man', '/man', '-man', '--man'}:
                if index + 1 < len(normalized):
                    return CLI_MAN_SECTION_ALIASES.get(normalized[index + 1], 'toc')
                return 'toc'
        return 'toc'


    @staticmethod
    def cliVersionText() -> str:
        try:
            return str(getVersion() or '1.0')
        except Exception:
            recordException('classes/_cli.py:323', None)
            return '1.0'


    @staticmethod
    def cliAboutText() -> str:
        return '\n'.join([
            'AI / CutiePie',
            'Desktop multi-model shell for ChatGTP, Gemini, Claude, and related tooling.',
            'https://www.cutiepy.org',
            f'Version: {cliVersionText()}',
            f'File: {Path(__file__).name}',
        ])


    @staticmethod
    def cliHelpText(section: str = 'toc') -> str:
        key = CLI_MAN_SECTION_ALIASES.get(str(section or 'toc').strip().lower(), 'toc')
        if key == 'about':
            return cliAboutText()
        return CLI_MAN_SECTIONS.get(key, CLI_MAN_SECTIONS['toc'])


    @staticmethod
    def cliUsageText() -> str:
        return CLI_MAN_SECTIONS['usage']

    @staticmethod
    def buildCliCommandsSection() -> str:
        """Auto-generate the commands reference from CLI_FLAG_SPECS so the man page is always in sync."""
        specs = getattr(Cli, 'CLI_FLAG_SPECS', {})
        if not specs:
            return CLI_MAN_SECTIONS.get('commands', '')
        lines = ['CutiePy CLI — commands', '', 'Site: https://www.cutiepy.org', '']
        for key, spec in specs.items():
            flags: set = spec.get('flags', set())
            desc: str = spec.get('description', '')
            value_label: str = spec.get('value_label') or ''
            phase_key: str = spec.get('phase_key') or ''
            if not flags or not desc:
                continue
            canonical = '--' + key.replace('_', '-')
            short_aliases = sorted(f for f in flags if len(f) <= 4 and not f.startswith('--'))
            long_aliases = sorted(f for f in flags if f not in {canonical} and f not in short_aliases)
            flag_col = canonical
            if value_label:
                flag_col += f' {value_label}'
            extras = ([f'/{a}' for a in short_aliases[:2]] + long_aliases[:1])
            if extras:
                flag_col += '  [' + '  '.join(extras) + ']'
            phase_note = f'  (phase: {phase_key})' if phase_key else ''
            lines.append(f'  {flag_col}')
            lines.append(f'      {desc}{phase_note}')
            lines.append('')
        return '\n'.join(lines)



_CLI_FUNCTION_ALIAS_NAMES = ('buildCliAliasSet', 'stripCliValueQuotes', 'normalizedCliTokens', 'cliTokenLooksLikeOption', 'readCliOption', 'collectUnknownCliArgs', 'cliHasAnyFlag', 'cliManSectionName', 'cliVersionText', 'cliAboutText', 'cliHelpText', 'cliUsageText')
(buildCliAliasSet, stripCliValueQuotes, normalizedCliTokens, cliTokenLooksLikeOption, readCliOption, collectUnknownCliArgs, cliHasAnyFlag, cliManSectionName, cliVersionText, cliAboutText, cliHelpText, cliUsageText) = (getattr(Cli, _name) for _name in _CLI_FUNCTION_ALIAS_NAMES)

for attrName, names, kwargs in (
    ('CLI_HEADLESS_FLAGS', ('headless',), {}), ('CLI_DEBUG_FLAGS', ('debug',), {}), ('CLI_MARIA_FLAGS', ('maria', 'mariadb'), {}),
    ('CLI_LANGUAGE_FLAGS', ('language', 'lang', 'lan', 'l', 'langauge', 'launguage'), {}), ('CLI_HELP_FLAGS', ('help', 'h', 'man'), {'includeQuestion': True}),
    ('CLI_USAGE_FLAGS', ('usage', 'u'), {}), ('CLI_ABOUT_FLAGS', ('about', 'a'), {}), ('CLI_VERSION_FLAGS', ('version', 'ver', 'v'), {}),
    ('CLI_DEBUGGER_QUERY_SURFACES_FLAGS', ('debugger-query-surfaces',), {}), ('CLI_DEBUGGER_EXEC_COMMAND_FLAGS', ('debugger-exec-command',), {}),
    ('CLI_DEBUGGER_CRON_COMMAND_FLAGS', ('debugger-cron-command',), {}), ('CLI_DEBUGGER_INTERVAL_FLAGS', ('debugger-interval', 'debugger-command-interval'), {}),
    ('CLI_DEBUGGER_COUNT_FLAGS', ('debugger-count', 'debugger-command-count'), {}), ('CLI_PROXY_FLAGS', ('proxy',), {}),
    ('CLI_DEPS_OFF_FLAGS', ('deps-off', 'skip-deps'), {}), ('CLI_LAUNCHER_PASS_THROUGH_FLAGS', ('ad-off', 'no-scan', 'offscreen', 'mtrace', 'trace', 'trace-verbose'), {}),
):
    setattr(Cli, attrName, buildCliAliasSet(*names, **kwargs))
# Each entry: (key, flags_set, takes_value, description, value_label, phase_key)
# description is REQUIRED — you cannot add a CLI arg without one.
# value_label: shown in usage as --flag VALUE_LABEL (None = flag only)
# phase_key: lifecycle phase that handles this arg at startup (None = handled pre-lifecycle)
_CLI_FLAG_SPEC_ROWS = (
    ('headless',                 Cli.CLI_HEADLESS_FLAGS,                 False, 'Run without Qt UI — background/server mode (sets QT_QPA_PLATFORM=offscreen before Qt starts)', None, None),
    ('debug',                    Cli.CLI_DEBUG_FLAGS,                    True,  'Enable app debug UI and extra logging; sub-flags: --debug=sql,trace. Part of the debugger tooling family (see --debugger-*)', 'FLAGS', None),
    ('maria',                    Cli.CLI_MARIA_FLAGS,                    False, 'Use MariaDB instead of the default SQLite database',                             None,      'construction-database'),
    ('language',                 Cli.CLI_LANGUAGE_FLAGS,                 True,  'Override the display language for this launch (e.g. Russian, Spanish)',          'LANG',    'construction-localization'),
    ('proxy',                    Cli.CLI_PROXY_FLAGS,                    True,  'Route supported provider traffic through the Flatline parent proxy',             'HOST:PORT', 'construction-core'),
    ('help',                     Cli.CLI_HELP_FLAGS,                     False, 'Show CLI help and table of contents',                                           None,      None),
    ('usage',                    Cli.CLI_USAGE_FLAGS,                    False, 'Show usage examples',                                                            None,      None),
    ('about',                    Cli.CLI_ABOUT_FLAGS,                    False, 'Print a short about block',                                                      None,      None),
    ('version',                  Cli.CLI_VERSION_FLAGS,                  False, 'Print the current CutiePy version',                                             None,      None),
    ('debugger_query_surfaces',  Cli.CLI_DEBUGGER_QUERY_SURFACES_FLAGS,  False, 'Print the available child debugger transport surfaces',                          None,      None),
    ('debugger_exec_command',    Cli.CLI_DEBUGGER_EXEC_COMMAND_FLAGS,    True,  'Execute Python code or a .py file path in the child debugger',                  'CODE',    None),
    ('debugger_cron_command',    Cli.CLI_DEBUGGER_CRON_COMMAND_FLAGS,    True,  'Repeatedly execute Python code or a .py file path in the child debugger',       'CODE',    None),
    ('debugger_interval',        Cli.CLI_DEBUGGER_INTERVAL_FLAGS,        True,  'Polling interval in seconds for --debugger-cron-command',                       'SECONDS', None),
    ('debugger_count',           Cli.CLI_DEBUGGER_COUNT_FLAGS,           True,  'Repeat count limit for --debugger-cron-command',                                'COUNT',   None),
    ('deps_off',                 Cli.CLI_DEPS_OFF_FLAGS,                 False, 'Skip launcher dependency checks (use for faster dev restarts)',                  None,      None),
    ('launcher_pass_through',    Cli.CLI_LAUNCHER_PASS_THROUGH_FLAGS,    False, 'Flags forwarded to the launcher (offscreen, trace, trace-verbose, ad-off, etc.)','',       None),
)
Cli.CLI_FLAG_SPECS = {
    key: {
        'flags': set(flags),
        'takes_value': takes_value,
        'description': description,
        'value_label': value_label,
        'phase_key': phase_key,
    }
    for key, flags, takes_value, description, value_label, phase_key in _CLI_FLAG_SPEC_ROWS
}
Cli.CLI_VALID_ALIASES = set().union(*[set(spec.get('flags', set())) for spec in Cli.CLI_FLAG_SPECS.values()]) if Cli.CLI_FLAG_SPECS else set()
# Regenerate the commands man section from the canonical specs so it's always in sync.
Cli.CLI_MAN_SECTIONS = dict(Cli.CLI_MAN_SECTIONS)
Cli.CLI_MAN_SECTIONS['commands'] = Cli.buildCliCommandsSection()
CLI_MAN_SECTIONS = Cli.CLI_MAN_SECTIONS
Cli.CLI_INFO_ONLY = bool(any(str(token or EMPTY_STRING).strip().lower() in (set(Cli.CLI_HELP_FLAGS) | set(Cli.CLI_USAGE_FLAGS) | set(Cli.CLI_ABOUT_FLAGS) | set(Cli.CLI_VERSION_FLAGS)) for token in list(sys.argv or [])[1:]))
Cli.HEADLESS = bool(os.environ.get('CUTIEPY_HEADLESS') or any(str(token or EMPTY_STRING).strip().lower() in set(Cli.CLI_HEADLESS_FLAGS) for token in list(sys.argv or [])[1:]))
if Cli.HEADLESS:
    os.environ['CUTIEPY_HEADLESS'] = '1'
if Cli.CLI_INFO_ONLY or Cli.HEADLESS:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
for attrName, envName, mode in (
    ('FLATLINE_OFFSCREEN_ACTIVE', 'FLATLINE_OFFSCREEN', 'bool'), ('FLATLINE_MANAGED_DISPLAY_ACTIVE', 'FLATLINE_MANAGED_DISPLAY', 'bool'),
    ('FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE', 'FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE', 'bool'), ('FLATLINE_CAPTURE_ENGINE_NAME', 'FLATLINE_CAPTURE_ENGINE', 'lower'),
    ('FLATLINE_BG_ACTIVE', 'FLATLINE_BG_ACTIVE', 'bool'), ('FLATLINE_BG_COLOR_VALUE', 'FLATLINE_BG_COLOR', 'strip'),
    ('FLATLINE_BG_ALPHA_VALUE', 'FLATLINE_BG_ALPHA', 'strip'), ('FLATLINE_XPRA_ALPHA_CAPABLE', 'FLATLINE_XPRA_ALPHA_CAPABLE', 'bool'),
    ('FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE', 'FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE', 'bool'),
):
    rawValue = str(os.environ.get(envName, EMPTY_STRING) or EMPTY_STRING).strip()
    setattr(Cli, attrName, rawValue.lower() in {'1', 'true', 'yes', 'on'} if mode == 'bool' else (rawValue.lower() if mode == 'lower' else rawValue))
if Cli.FLATLINE_OFFSCREEN_ACTIVE:
    platformName = str(os.environ.get('FLATLINE_QT_PLATFORM', os.environ.get('QT_QPA_PLATFORM', 'offscreen')) or 'offscreen').strip() or 'offscreen'
    os.environ['QT_QPA_PLATFORM'] = platformName

# module aliases for split code that still expects monolith globals
_CLI_ALIAS_NAMES = ('CLI_HEADLESS_FLAGS', 'CLI_DEBUG_FLAGS', 'CLI_MARIA_FLAGS', 'CLI_LANGUAGE_FLAGS', 'CLI_HELP_FLAGS', 'CLI_USAGE_FLAGS', 'CLI_ABOUT_FLAGS', 'CLI_VERSION_FLAGS', 'CLI_DEBUGGER_QUERY_SURFACES_FLAGS', 'CLI_DEBUGGER_EXEC_COMMAND_FLAGS', 'CLI_DEBUGGER_CRON_COMMAND_FLAGS', 'CLI_DEBUGGER_INTERVAL_FLAGS', 'CLI_DEBUGGER_COUNT_FLAGS', 'CLI_PROXY_FLAGS', 'CLI_DEPS_OFF_FLAGS', 'CLI_LAUNCHER_PASS_THROUGH_FLAGS', 'CLI_MAN_SECTIONS', 'CLI_MAN_SECTION_ALIASES', 'CLI_FLAG_SPECS', 'CLI_VALID_ALIASES', 'CLI_INFO_ONLY', 'QT_INJECTED_CLI_PREFIXES', 'QT_INJECTED_CLI_FLAGS', 'FLATLINE_OFFSCREEN_ACTIVE', 'FLATLINE_MANAGED_DISPLAY_ACTIVE', 'FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE', 'FLATLINE_CAPTURE_ENGINE_NAME', 'FLATLINE_BG_ACTIVE', 'FLATLINE_BG_COLOR_VALUE', 'FLATLINE_BG_ALPHA_VALUE', 'FLATLINE_XPRA_ALPHA_CAPABLE', 'FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE')
(CLI_HEADLESS_FLAGS, CLI_DEBUG_FLAGS, CLI_MARIA_FLAGS, CLI_LANGUAGE_FLAGS, CLI_HELP_FLAGS, CLI_USAGE_FLAGS, CLI_ABOUT_FLAGS, CLI_VERSION_FLAGS, CLI_DEBUGGER_QUERY_SURFACES_FLAGS, CLI_DEBUGGER_EXEC_COMMAND_FLAGS, CLI_DEBUGGER_CRON_COMMAND_FLAGS, CLI_DEBUGGER_INTERVAL_FLAGS, CLI_DEBUGGER_COUNT_FLAGS, CLI_PROXY_FLAGS, CLI_DEPS_OFF_FLAGS, CLI_LAUNCHER_PASS_THROUGH_FLAGS, CLI_MAN_SECTIONS, CLI_MAN_SECTION_ALIASES, CLI_FLAG_SPECS, CLI_VALID_ALIASES, CLI_INFO_ONLY, QT_INJECTED_CLI_PREFIXES, QT_INJECTED_CLI_FLAGS, FLATLINE_OFFSCREEN_ACTIVE, FLATLINE_MANAGED_DISPLAY_ACTIVE, FLATLINE_ALLOW_MANAGED_DISPLAY_WEBENGINE, FLATLINE_CAPTURE_ENGINE_NAME, FLATLINE_BG_ACTIVE, FLATLINE_BG_COLOR_VALUE, FLATLINE_BG_ALPHA_VALUE, FLATLINE_XPRA_ALPHA_CAPABLE, FLATLINE_EXPERIMENTAL_ALPHA_CAPABLE) = (getattr(Cli, _name) for _name in _CLI_ALIAS_NAMES)

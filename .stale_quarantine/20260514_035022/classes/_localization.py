#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
import html, sys
from enum import Enum
from ._fallbacks import FallbackContainer, EMPTY_STRING, ucwords, warnRuntime
try:
    from languages import CutiePyDictKey
except Exception:
    recordException('classes/_localization.py:9', None)
    class CutiePyDictKey:
        VALUE='value'; NAME='name'; CHATGTP='chatgtp'; GPT='gpt'; CHATGPT='chatgpt'; GEMINI='gemini'; CLAUDE='claude'; OLLAMA='ollama'; COPILOT='copilot'; AZURE='azure'; AZUREOPENAI='azureopenai'

class _TokenValue(str):
    @property
    def value(self):
        return str(self)
    @property
    def name(self):
        return str(self).upper()

class _TokenNamespace:
    def __getattr__(self, name):
        value = _TokenValue(str(name).lower())
        setattr(self, name, value)
        return value
    def __iter__(self):
        return iter(())

class _LocalizationValueMap(dict):
    """Dynamic fallback map used when split localization tables are not populated yet."""
    def __init__(self, libraryName: str = EMPTY_STRING):
        super().__init__()
        self.libraryName = str(libraryName or EMPTY_STRING)
    def __missing__(self, token):
        value = L10n.LocalizationTokenValue(self, self.libraryName, token)
        self[token] = value
        return value
    def get(self, token, default=None):
        if token in self:
            return dict.get(self, token, default)
        if default is not None:
            return default
        return self.__missing__(token)

CutiePyLocalizationTokenEnum = _TokenNamespace()
CutiePyLocalizationLabelsEnum = CutiePyLocalizationTokenEnum
CutiePyLocalizationMenuTextEnum = CutiePyLocalizationTokenEnum
CutiePyLocalizationButtonsEnum = CutiePyLocalizationTokenEnum
CutiePyLocalizationInputsEnum = CutiePyLocalizationTokenEnum
CutiePyLanguageEnumStatic = _TokenNamespace()
LOCALIZATION_ENUM_BY_KEY = {}
LOCALIZATION_TOKEN_KEY_BY_ENUM_VALUE = {}
LOCALIZATION_TOKEN_KEY_BY_ENUM_NAME = {}

class L10n(FallbackContainer):
    CutiePyLocalizationTokenEnum = CutiePyLocalizationTokenEnum
    CutiePyLocalizationLabelsEnum = CutiePyLocalizationLabelsEnum
    CutiePyLocalizationMenuTextEnum = CutiePyLocalizationMenuTextEnum
    CutiePyLocalizationButtonsEnum = CutiePyLocalizationButtonsEnum
    CutiePyLocalizationInputsEnum = CutiePyLocalizationInputsEnum
    LOCALIZATION_ENUM_BY_KEY = LOCALIZATION_ENUM_BY_KEY

    @staticmethod
    def stripEmbeddedLocalizationPayloads():
        return []

    @staticmethod
    def resolveLocalizationTokenEnum(token):
        return token

    @staticmethod
    def resolveLocalizationOwner(owner=None):
        return owner

    @staticmethod
    def localizationFallbackText(tokenKey: str) -> str:
        return ucwords(str(getattr(tokenKey, 'value', tokenKey) or EMPTY_STRING))

    class LocalizationTokenValue:
        def __init__(self, accessor=None, libraryName: str = EMPTY_STRING, token=None):
            self.accessor = accessor
            self.libraryName = str(libraryName or EMPTY_STRING)
            self.token = token
        def getText(self, language=None):
            return L10n.localizationFallbackText(self.token)
        def text(self, language=None):
            return self.getText(language)

    class Localization:
        LANG_ENGLISH = 0
        LANG_ENGLISH_BRITISH = 1
        LANG_SPANISH = 2
        LANG_PORTUGUESE = 3
        LANG_ITALIAN = 4
        LANG_RUSSIAN = 5
        LANG_GERMAN = 6
        LANG_FRENCH = 7
        LANG_DUTCH = 8
        LANG_ARABIC = 9
        LANG_CHINESE = 10
        LANG_HINDI = 11
        currentLanguage = 0
        LANGUAGE_NAMES = {0: 'English', 1: 'English (UK)', 2: 'Spanish', 3: 'Portuguese', 4: 'Italian', 5: 'Russian', 6: 'German', 7: 'French', 8: 'Dutch', 9: 'Arabic', 10: 'Chinese', 11: 'Hindi'}
        LANGUAGE_NATIVE_NAMES = dict(LANGUAGE_NAMES)
        LANGUAGE_FLAG_NAMES = {key: 'flag_en' for key in LANGUAGE_NAMES}
        STRINGS = {}
        LABEL = 1; TEXT_ELEMENT = 2; MENU = 3; DIALOG = 4
        @classmethod
        def normalizeLanguage(cls, value=None):
            try: return int(value if value is not None else cls.currentLanguage)
            except Exception:
                recordException('classes/_localization.py:111', None)
                return 0
        @classmethod
        def require(cls, token, language=None, libraryName: str = EMPTY_STRING):
            return L10n.localizationFallbackText(token)
        @classmethod
        def installRuntimeBindings(cls):
            cls.engine = getattr(cls, 'engine', None) or object()
            for _mapName in ('tokens', 'labels', 'buttons', 'inputs', 'menuText', 'formats', 'keys'):
                setattr(cls, _mapName, _LocalizationValueMap(_mapName))
            return cls.engine
        @classmethod
        def languageName(cls, value): return cls.LANGUAGE_NAMES.get(cls.normalizeLanguage(value), 'English')
        @classmethod
        def languageNativeName(cls, value): return cls.LANGUAGE_NATIVE_NAMES.get(cls.normalizeLanguage(value), 'English')
        @classmethod
        def languageDisplayOrder(cls): return [0]
        @classmethod
        def languageChoiceLabel(cls, value): return cls.languageName(value)
        @classmethod
        def languageFlagName(cls, value): return cls.LANGUAGE_FLAG_NAMES.get(cls.normalizeLanguage(value), 'flag_en')
        @classmethod
        def setLanguage(cls, value): cls.currentLanguage = cls.normalizeLanguage(value); return cls.currentLanguage
        @classmethod
        def helpHtml(cls, app, language=None): return '<h1>Help Center</h1>'
        @classmethod
        def changelogHtml(cls, app, rows, language=None): return '<h1>Changelog</h1>'

    class Menu:
        def __init__(self, app):
            self.app = app
            self.menus = {}
            self.actions = {}
            self.modelGroups = []
            try:
                from PySide6.QtWidgets import QMenuBar
                self.bar = QMenuBar(getattr(app, 'mainWindow', None))
            except Exception:
                recordException('classes/_localization.py:147', None)
                from ._fallbacks import FallbackObject
                self.bar = FallbackObject()
        def addAction(self, menu, key: str, text: str, callback=None, shortcut=None):
            try:
                from PySide6.QtGui import QAction
                action = QAction(str(text or key), self.bar)
                if callback is not None and hasattr(action, 'triggered'):
                    action.triggered.connect(callback)
                if shortcut is not None:
                    action.setShortcut(shortcut)
                menu.addAction(action)
            except Exception:
                recordException('classes/_localization.py:159', None)
                from ._fallbacks import FallbackObject
                action = FallbackObject()
            self.actions[key] = action
            return action
        def disable(self, key):
            try: self.actions[key].setEnabled(False)
            except Exception:
                recordException('classes/_localization.py:166', None)
                pass
        def enable(self, key):
            try: self.actions[key].setEnabled(True)
            except Exception:
                recordException('classes/_localization.py:169', None)
                pass
        def toHTML(self):
            return '<ul></ul>'

    @staticmethod
    def localizationTokenText(app, token, default: str | None = None):
        return str(default) if default is not None else L10n.localizationFallbackText(token)
    @staticmethod
    def localizationKeyText(app, token, default: str = EMPTY_STRING):
        loc = L10n.resolveLocalizationOwner(app)
        mapping = getattr(loc, 'keys', None)
        if isinstance(mapping, dict):
            try:
                return mapping[token].getText(getattr(loc, 'currentLanguage', None))
            except Exception:
                recordException('classes/_localization.py:183', None)
                pass
        return str(default or L10n.localizationFallbackText(token))
    @staticmethod
    def localizationLabelText(app, token, default: str = EMPTY_STRING):
        loc = L10n.resolveLocalizationOwner(app)
        mapping = getattr(loc, 'labels', None)
        if mapping is not None:
            try:
                return mapping[token].getText(getattr(loc, 'currentLanguage', None))
            except Exception:
                recordException('classes/_localization.py:193', None)
                pass
        return L10n.localizationKeyText(app, token, default)
    @staticmethod
    def localizationButtonText(app, token, default: str = EMPTY_STRING):
        loc = L10n.resolveLocalizationOwner(app)
        mapping = getattr(loc, 'buttons', None)
        if mapping is not None:
            try:
                return mapping[token].getText(getattr(loc, 'currentLanguage', None))
            except Exception:
                recordException('classes/_localization.py:203', None)
                pass
        return L10n.localizationKeyText(app, token, default)
    @staticmethod
    def localizationInputText(app, token, default: str = EMPTY_STRING):
        loc = L10n.resolveLocalizationOwner(app)
        mapping = getattr(loc, 'inputs', None)
        if mapping is not None:
            try:
                return mapping[token].getText(getattr(loc, 'currentLanguage', None))
            except Exception:
                recordException('classes/_localization.py:213', None)
                pass
        return L10n.localizationKeyText(app, token, default)
    @staticmethod
    def localizationMenuText(app, token, default: str = EMPTY_STRING):
        loc = L10n.resolveLocalizationOwner(app)
        mapping = getattr(loc, 'menuText', None)
        if mapping is not None:
            try:
                return mapping[token].getText(getattr(loc, 'currentLanguage', None))
            except Exception:
                recordException('classes/_localization.py:223', None)
                pass
        return L10n.localizationKeyText(app, token, default)
    @staticmethod
    def localizationFormatText(app, token, default: str = EMPTY_STRING, **kwargs):
        text = L10n.localizationKeyText(app, token, default)
        try: return text.format(**kwargs)
        except Exception:
            recordException('classes/_localization.py:230', None)
            return text
    @staticmethod
    def localize(app, token, default: str = EMPTY_STRING, **kwargs) -> str:
        """Single entry-point for all localized strings. Replaces the typed variants.

        Usage:
            localize(self, CutiePyLocalizationTokenEnum.SAVE, 'Save')
            localize(self, CutiePyLocalizationTokenEnum.SAVED_FILE_TO, 'Saved to {target}', target=path)
        """
        loc = L10n.resolveLocalizationOwner(app)
        text: str = EMPTY_STRING
        for map_name in ('tokens', 'buttons', 'labels', 'inputs', 'menuText', 'keys'):
            mapping = getattr(loc, map_name, None)
            if mapping is not None:
                try:
                    text = mapping[token].getText(getattr(loc, 'currentLanguage', None))
                    if text:
                        break
                except Exception:
                    recordException('classes/_localization.py:localize', None)
        if not text:
            text = str(default or L10n.localizationFallbackText(token))
        if kwargs:
            try:
                text = text.format(**kwargs)
            except Exception:
                recordException('classes/_localization.py:localize:format', None)
        return text

    @staticmethod
    def localized(app, key, default: str = EMPTY_STRING, element=None):
        return str(default or L10n.localizationFallbackText(key))
    @staticmethod
    def providerDisplayNameLocalized(app, providerName: str):
        return ucwords(providerName or 'Provider')
    @staticmethod
    def webEngineAvailable(*args, **kwargs):
        return False
    @staticmethod
    def disableWebEngine(*args, **kwargs):
        return None
    @staticmethod
    def applyManagedDisplayBackground(*args, **kwargs):
        return False
    @staticmethod
    def startupHealthy(*args, **kwargs):
        return True
    @staticmethod
    def installLocalizationRuntimeBindings():
        return L10n.Localization.installRuntimeBindings()

_L10N_ALIAS_NAMES = ('Localization', 'Menu', 'resolveLocalizationTokenEnum', 'resolveLocalizationOwner', 'localize', 'localizationTokenText', 'localizationKeyText', 'localizationLabelText', 'localizationButtonText', 'localizationInputText', 'localizationMenuText', 'localizationFormatText', 'localized', 'providerDisplayNameLocalized', 'webEngineAvailable', 'disableWebEngine', 'applyManagedDisplayBackground', 'startupHealthy', 'installLocalizationRuntimeBindings', 'LocalizationTokenValue')
(Localization, Menu, resolveLocalizationTokenEnum, resolveLocalizationOwner, localize, localizationTokenText, localizationKeyText, localizationLabelText, localizationButtonText, localizationInputText, localizationMenuText, localizationFormatText, localized, providerDisplayNameLocalized, webEngineAvailable, disableWebEngine, applyManagedDisplayBackground, startupHealthy, installLocalizationRuntimeBindings, LocalizationTokenValue) = (getattr(L10n, _name) for _name in _L10N_ALIAS_NAMES)

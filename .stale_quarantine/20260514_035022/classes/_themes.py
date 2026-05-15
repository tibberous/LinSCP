#!/usr/bin/env python3
from __future__ import annotations
from ._exception_recording import recordException, installExceptionRecorderBuiltin
from dataclasses import dataclass
from typing import ClassVar
from ._fallbacks import FallbackContainer, EMPTY_STRING
try:
    from PySide6.QtWidgets import QFrame, QDialog, QWidget, QVBoxLayout, QLabel
except Exception:
    recordException('classes/_themes.py:8', None)
    QFrame = QDialog = QWidget = object
    QVBoxLayout = QLabel = None

class _IconLibrary:
    ICON_ALIASES = {
        'attach': 'paperclip', 'photo': 'camera', 'screenshot': 'camera',
        'speaker': 'volume-2', 'speaker-playing': 'pause-circle',
        'api-key': 'key-round', 'api_keys': 'key-round', 'save_pdf': 'file-down',
        'save-pdf': 'file-down', 'save-as': 'save', 'save_as': 'save',
        'previous': 'chevron-left', 'next': 'chevron-right', 'fit-width': 'maximize',
        'fit_width': 'maximize', 'help': 'circle-help', 'update': 'refresh-cw',
        'delete': 'trash-2', 'trash': 'trash-2', 'test-connection': 'plug-zap',
        'test_connection': 'plug-zap', 'reset': 'rotate-ccw', 'speech': 'message-square-text',
    }

    def __init__(self):
        try:
            from pathlib import Path
            self.baseDir = Path(__file__).resolve().parents[1]
        except Exception:
            self.baseDir = None

    def _normalize(self, name):
        key = str(name or '').strip().lower().replace('_', '-').replace(' ', '-')
        return self.ICON_ALIASES.get(key, key)

    def _iconPath(self, name):
        try:
            key = self._normalize(name)
            if not key or self.baseDir is None:
                return None
            path = self.baseDir / 'assets' / 'icons' / f'{key}.svg'
            if path.exists():
                return path
        except Exception:
            pass
        return None

    def getSVGIcon(self, name='', size=18, *args, **kwargs):
        try:
            from PySide6.QtGui import QIcon
            path = self._iconPath(name)
            if path is not None:
                return QIcon(str(path))
            return QIcon()
        except Exception:
            recordException('classes/_themes.py:_IconLibrary.getSVGIcon', None)
            return None

    def getEmbeddedSvgIcon(self, name='', width=18, height=18, *args, **kwargs):
        return self.getSVGIcon(name, max(int(width or 18), int(height or 18)))

    def getSvgMarkup(self, name='', size=18, *args, **kwargs):
        path = self._iconPath(name)
        if path is None:
            return ''
        try:
            text = path.read_text(encoding='utf-8', errors='replace')
            # Keep SVGs self-contained and scalable for QLabel / HTML views.
            return text.replace('width="24"', f'width="{int(size or 18)}"').replace('height="24"', f'height="{int(size or 18)}"')
        except Exception:
            return ''

class Themes(FallbackContainer):
    class Theme:
        name: str
        bg: str
        text: str
        muted: str
        accent: str
        button_text: str
        divider: str
        attach: str
        send: str
        panel: str
        header_bg: str
        header_text: str
        warn: str
        bg_chat: str
        bg_input: str
        menubar_bg: str
        menu_bg: str
        bg_modal: str
        clear: str
        bg_panel: str
        output_text: str
        input_text: str
        panel_border: str
        library: object
        HELP_CENTER = 'help_center'
        SPEECH_BUBBLE = 'speech_bubble'
        SPEECH_BUBBLE_INIT = 'speech_bubble_init'
        _PALETTES = [
            # 0 — CutiePy Office glass, the only built-in/default theme.
            dict(
                name='cutiepy-office-glass',
                bg='#F3D600',
                text='#111827',
                muted='#50617A',
                accent='#0B63CE',
                button_text='#FFFFFF',
                divider='#D7C24C',
                attach='#D51E3B',
                send='#0B63CE',
                panel='#FFFFFF',
                header_bg='#08204A',
                header_text='#0B1838',
                warn='#DC2626',
                bg_chat='#FFFFFF',
                bg_input='#FFFFFF',
                menubar_bg='#08204A',
                menu_bg='#0B2A5B',
                bg_modal='#FFFFFF',
                clear='#F4F7FF',
                read_bg='#0B63CE',
                read_fg='#FFFFFF',
                window_bg_gradient='qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FFF36A,stop:0.30 #FFE300,stop:0.62 #F0CF00,stop:1 #DDB800)',
                menu_glass_gradient='qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1C57A8,stop:0.48 #0D397B,stop:0.52 #08285F,stop:1 #041B42)',
                menu_item_hover='qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:0.48 #F3F8FF,stop:1 #C9DBF8)',
                button_glass_top='#FFFFFF',
                button_glass_mid='#F7FBFF',
                button_glass_bottom='#D9E7F8',
                shadow_color='rgba(0,0,0,0.24)',
            ),
        ]

        def __init__(self, index: int = 0):
            self.index = 0
            p = self._PALETTES[0]
            for k, v in p.items():
                setattr(self, k, v)
            self.bg_panel = self.panel
            self.output_text = self.text
            self.input_text = self.text
            self.panel_border = f'1px solid {self.divider}'
            self.library = _IconLibrary()

        @classmethod
        def generateTheme(cls, index: int = 0): return cls(0)
        @classmethod
        def setTheme(cls, *args, **kwargs): return cls.generateTheme(0)
        def isOfficeDefault(self): return True
        def panelColor(self, provider: str = EMPTY_STRING):
            key = str(provider or EMPTY_STRING).strip().lower()
            return {
                'chatgtp': '#00A67E', 'chatgpt': '#00A67E',
                'gemini': '#1A73E8',
                'claude': '#EF5B22',
                'ollama': '#5B35F2', 'gpt-oss:20b': '#5B35F2',
                'azure': '#0078D4', 'copilot': '#0078D4', 'azure ai': '#0078D4',
            }.get(key, self.accent)
        def sendButtonColor(self, provider: str = EMPTY_STRING): return '#0B63CE'
        def panelImageKey(self, provider: str = EMPTY_STRING): return EMPTY_STRING
        def generateCSS(self): return ''
        @classmethod
        def parseXML(cls, *args, **kwargs): return cls.generateTheme(0)
        @classmethod
        def fromXML(cls, *args, **kwargs): return cls.parseXML(*args, **kwargs)
        def storedHTMLWidget(self, *args, **kwargs): return ''
    class Sounds:
        application = 'application'
        click = 'click'
        open = 'open'
        close = 'close'
        openModal = 'open_modal'
        closeModal = 'close_modal'
        enable = 'enable'
        disable = 'disable'
        error = 'error'
        success = 'success'
        popup = 'popup'
        shell = 'shell'
        @classmethod
        def all(cls):
            return ['application', 'click', 'open_modal', 'close_modal', 'enable', 'disable', 'error', 'success', 'popup', 'shell']
        @classmethod
        def displayName(cls, eventName):
            return str(eventName or '').replace('_', ' ').title()
    class SoundSchemeRecord: pass
    class ThemeModal(QDialog):
        def __init__(self, *args, **kwargs):
            try: super().__init__(*args, **kwargs)
            except Exception:
                recordException('classes/_themes.py:64', None)
                pass
    class Handbook:
        def __init__(self, providerName: str = EMPTY_STRING, *args, **kwargs): self.providerName = providerName
        def html(self): return '<h1>Handbook</h1>'
    class HandbookModal(ThemeModal): pass
    class UpdatesDialog(ThemeModal):
        MANIFEST_URL = ''
        DOWNLOAD_URL = ''
    class PreferencesExportDialog(ThemeModal): pass
    class ThemedPanelBox(QFrame):
        def __init__(self, title: str = EMPTY_STRING, imageKey: str = EMPTY_STRING, *args, **kwargs):
            try:
                super().__init__(*args, **kwargs)
                self.title = title; self.imageKey = imageKey
            except Exception:
                recordException('classes/_themes.py:78', None)
                self.title = title; self.imageKey = imageKey

_THEMES_ALIAS_NAMES = ('Theme', 'Sounds', 'SoundSchemeRecord', 'ThemeModal', 'Handbook', 'HandbookModal', 'UpdatesDialog', 'PreferencesExportDialog', 'ThemedPanelBox')
(Theme, Sounds, SoundSchemeRecord, ThemeModal, Handbook, HandbookModal, UpdatesDialog, PreferencesExportDialog, ThemedPanelBox) = (getattr(Themes, _name) for _name in _THEMES_ALIAS_NAMES)

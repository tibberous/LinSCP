#!/usr/bin/env python3
from __future__ import annotations

class Tooltips:
    """Central tooltip registry for CutiePy/QDpie controls.

    All button tooltip text should live here instead of being scattered as raw
    strings across the UI. Runtime code can still pass a fallback when a label is
    dynamic, but this registry owns the defaults and the automatic repair pass.
    """

    TEXT_BY_KEY = {
        'send': 'Send the current prompt to this model.',
        'attach': 'Attach files to this model request.',
        'paperclip': 'Attach files to this model request.',
        'photo': 'Send a screenshot or image context.',
        'camera': 'Send a screenshot or image context.',
        'screenshot': 'Send a screenshot or image context.',
        'speech': 'Speech, dictation, and voice helpers.',
        'mic': 'Start speech-to-text input.',
        'stop': 'Stop the current response or running task.',
        'speaker': 'Read this model response aloud.',
        'speaker-playing': 'Pause read aloud.',
        'autoprompt': 'Configure automatic prompt retry for this provider.',
        'settings': 'Open settings for this feature.',
        'api_keys': 'Open provider API key settings.',
        'api-key': 'Open provider API key settings.',
        'save': 'Save changes.',
        'save_as': 'Save to a new file.',
        'save-pdf': 'Save this view as a PDF.',
        'cancel': 'Cancel and close without saving.',
        'close': 'Close this window.',
        'copy': 'Copy the selected text.',
        'copy_all': 'Copy all text.',
        'print': 'Print this view.',
        'search': 'Search within this view.',
        'previous': 'Go to the previous result.',
        'next': 'Go to the next result.',
        'zoom_in': 'Zoom in.',
        'zoom-out': 'Zoom out.',
        'zoom_out': 'Zoom out.',
        'fit_width': 'Fit the page to the window width.',
        'help': 'Open help for this screen.',
        'update': 'Check for updates.',
        'add': 'Add a new item.',
        'delete': 'Delete the selected item.',
        'trash': 'Delete the selected item.',
        'thumb-up': 'Mark this response as helpful.',
        'thumb-down': 'Mark this response as not helpful.',
        'feed': 'Feed this item.',
        'clean': 'Clean this item.',
        'test_connection': 'Test the current connection settings.',
        'reset': 'Reset this value.',
        'globe': 'Choose the application language.',
        'language': 'Choose the application language.',
    }

    TEXT_ALIASES = {
        '+': 'zoom_in',
        '＋': 'zoom_in',
        '-': 'zoom_out',
        '−': 'zoom_out',
        '▶': 'send',
        '⏹': 'stop',
        '✕': 'close',
        'x': 'close',
        'api keys…': 'api_keys',
        'api keys...': 'api_keys',
        'save pdf': 'save-pdf',
        'save as': 'save_as',
        'fit width': 'fit_width',
        'test connection': 'test_connection',
        'force root password reset': 'reset',
        'open handbook': 'help',
    }

    ICON_BY_KEY = {
        'send': 'send', 'attach': 'paperclip', 'paperclip': 'paperclip',
        'photo': 'camera', 'camera': 'camera', 'screenshot': 'camera',
        'speech': 'message-square-text', 'mic': 'mic', 'stop': 'square',
        'speaker': 'volume-2', 'speaker-playing': 'pause-circle',
        'autoprompt': 'settings', 'settings': 'settings', 'api_keys': 'key-round',
        'api-key': 'key-round', 'save': 'save', 'save_as': 'save',
        'save-pdf': 'file-down', 'cancel': 'circle-x', 'close': 'x',
        'copy': 'copy', 'copy_all': 'copy', 'print': 'printer',
        'search': 'search', 'previous': 'chevron-left', 'next': 'chevron-right',
        'zoom_in': 'zoom-in', 'zoom-out': 'zoom-out', 'zoom_out': 'zoom-out',
        'fit_width': 'maximize', 'help': 'circle-help', 'update': 'refresh-cw',
        'add': 'plus', 'delete': 'trash-2', 'trash': 'trash-2',
        'thumb-up': 'thumb-up', 'thumb-down': 'thumb-down',
        'feed': 'utensils', 'clean': 'sparkles', 'test_connection': 'plug-zap',
        'reset': 'rotate-ccw', 'globe': 'globe', 'language': 'globe',
    }

    @classmethod
    def normalize(cls, value: object) -> str:
        text = str(value or '').strip().lower()
        text = text.replace('&', '').replace('_', ' ').replace('-', ' ')
        text = ' '.join(text.split())
        if text in cls.TEXT_ALIASES:
            return cls.TEXT_ALIASES[text]
        return text.replace(' ', '_')

    @classmethod
    def tooltip(cls, key: object, fallback: str = '') -> str:
        normalized = cls.normalize(key)
        return str(cls.TEXT_BY_KEY.get(normalized) or cls.TEXT_BY_KEY.get(str(key or '').strip()) or fallback or '').strip()

    @classmethod
    def iconName(cls, key: object, fallback: str = '') -> str:
        normalized = cls.normalize(key)
        return str(cls.ICON_BY_KEY.get(normalized) or fallback or '').strip()

    @classmethod
    def keyForButton(cls, button) -> str:
        candidates = []
        for attr in ('objectName', 'accessibleName', 'text'):
            try:
                value = getattr(button, attr)()
                if value:
                    candidates.append(value)
            except Exception:
                pass
        for prop in ('tooltipKey', 'iconName', 'actionKey'):
            try:
                value = button.property(prop)
                if value:
                    candidates.append(value)
            except Exception:
                pass
        for candidate in candidates:
            key = cls.normalize(candidate)
            if key in cls.TEXT_BY_KEY or key in cls.ICON_BY_KEY:
                return key
        return cls.normalize(candidates[0]) if candidates else ''

    @classmethod
    def set(cls, button, key: object, fallback: str = ''):
        if button is None:
            return None
        tip = cls.tooltip(key, fallback)
        try:
            if tip:
                button.setToolTip(tip)
                button.setAccessibleDescription(tip)
        except Exception:
            pass
        try:
            normalized = cls.normalize(key)
            if normalized:
                button.setProperty('tooltipKey', normalized)
        except Exception:
            pass
        return button

    @classmethod
    def applyMissing(cls, root, iconProvider=None) -> int:
        if root is None:
            return 0
        count = 0
        try:
            from PySide6.QtWidgets import QPushButton, QToolButton, QAbstractButton
        except Exception:
            try:
                from PyQt6.QtWidgets import QPushButton, QToolButton, QAbstractButton
            except Exception:
                return 0
        children = []
        try:
            children.extend(root.findChildren(QAbstractButton))
        except Exception:
            pass
        for button in children:
            try:
                existing = str(button.toolTip() or '').strip()
            except Exception:
                existing = ''
            key = cls.keyForButton(button)
            if not existing:
                tip = cls.tooltip(key, '')
                if not tip:
                    try:
                        text = str(button.text() or '').strip()
                    except Exception:
                        text = ''
                    tip = f'{text} button' if text else 'Button'
                cls.set(button, key or tip, tip)
                count += 1
            if iconProvider is not None:
                try:
                    has_icon = not button.icon().isNull()
                except Exception:
                    has_icon = False
                iconName = cls.iconName(key)
                if iconName and not has_icon:
                    try:
                        button.setIcon(iconProvider(iconName, 18))
                    except Exception:
                        pass
        return count

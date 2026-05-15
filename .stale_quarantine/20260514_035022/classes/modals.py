#!/usr/bin/env python3
from __future__ import annotations

"""Modal-facing attachment helpers.

This module is intentionally safe to import even in headless/test contexts where
Qt bindings are not installed.  In GUI mode it uses QFileDialog and QComboBox;
in headless mode it still exposes Attachment so Comport and non-GUI tests can
validate the contract.
"""

import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:  # prefer PySide6 in CutiePy runtime
    from PySide6.QtWidgets import QWidget, QComboBox, QFileDialog  # type: ignore
except Exception:  # pragma: no cover - fallback for Qt-free detector runs
    try:
        from PyQt6.QtWidgets import QWidget, QComboBox, QFileDialog  # type: ignore
    except Exception:  # pragma: no cover
        class QWidget:  # type: ignore
            pass
        class QFileDialog:  # type: ignore
            @staticmethod
            def getOpenFileNames(*_args, **_kwargs):
                return [], ''
        class QComboBox:  # type: ignore
            def __init__(self, *_args, **_kwargs):
                self._items: list[tuple[str, Any]] = []
                self._enabled = False
                self._current = -1
            def setObjectName(self, *_args): pass
            def setEditable(self, *_args): pass
            def setMinimumWidth(self, *_args): pass
            def setToolTip(self, *_args): pass
            def setVisible(self, *_args): pass
            def addItem(self, label, data=None):
                self._items.append((str(label), data)); self._current = max(0, self._current)
            def clear(self): self._items.clear(); self._current = -1
            def count(self): return len(self._items)
            def itemData(self, index): return self._items[index][1] if 0 <= index < len(self._items) else None
            def removeItem(self, index):
                if 0 <= index < len(self._items): self._items.pop(index)
            def currentIndex(self): return self._current
            def setCurrentIndex(self, index): self._current = int(index)
            def setEnabled(self, value): self._enabled = bool(value)
            def view(self):
                class _View:
                    class _Signal:
                        def connect(self, *_args, **_kwargs): pass
                    doubleClicked = _Signal()
                return _View()


@dataclass
class Attachment:
    path: str = ''
    name: str = 'file'
    mime: str = ''
    kind: str = 'file'
    text: str = ''
    data: Any = None
    size: int = 0
    source: str = 'ui'

    @classmethod
    def from_path(cls, path: str | Path) -> 'Attachment':
        p = Path(str(path or '')).expanduser()
        name = p.name or 'file'
        mime = mimetypes.guess_type(str(p))[0] or 'application/octet-stream'
        suffix = p.suffix.lower()
        kind = 'image' if mime.startswith('image/') else ('pdf' if suffix == '.pdf' or mime == 'application/pdf' else ('text' if mime.startswith('text/') else 'file'))
        try:
            size = int(p.stat().st_size) if p.exists() else 0
        except Exception:
            size = 0
        return cls(path=str(p), name=name, mime=mime, kind=kind, size=size)

    @classmethod
    def from_screenshot(cls, path: str | Path) -> 'Attachment':
        item = cls.from_path(path)
        item.kind = 'image'
        item.mime = item.mime or 'image/png'
        item.source = 'screenshot-button'
        return item

    @classmethod
    def choose_files(cls, parent: QWidget | None = None, start_dir: str | Path = '', caption: str = 'Attach Files') -> list['Attachment']:
        files, _ = QFileDialog.getOpenFileNames(
            parent,
            caption,
            str(start_dir or Path.cwd()),
            'Supported Files (*.png *.jpg *.jpeg *.gif *.webp *.bmp *.pdf *.txt *.md *.py *.php *.js *.ts *.html *.htm *.css *.json *.xml *.csv *.ini *.conf *.yaml *.yml *.sql *.log);;All Files (*.*)',
        )
        return [cls.from_path(item) for item in list(files or [])]

    def label(self) -> str:
        suffix = f' ({self.size} bytes)' if self.size else ''
        return f'{self.name}{suffix}'

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {'kind': self.kind or 'file', 'name': self.name or 'file', 'mime': self.mime or '', 'path': self.path or ''}
        if self.text:
            payload['text'] = self.text
        if self.data is not None:
            payload['data'] = self.data
        if self.size:
            payload['size'] = int(self.size)
        return payload


class AttachmentComboBox(QComboBox):
    """Dropdown attached-file display. Double-clicking an item unattaches it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName('attachmentComboBox')
        self.setEditable(False)
        self.setMinimumWidth(180)
        self.setToolTip('Attached files. Double-click an item to unattach it.')
        try:
            self.view().doubleClicked.connect(self._remove_index)
        except Exception:
            pass
        self.refresh_placeholder()

    def refresh_placeholder(self) -> None:
        if self.count() <= 0:
            self.addItem('No attachments', None)
            self.setEnabled(False)
        else:
            self.setEnabled(True)

    def clear_attachments(self) -> None:
        self.clear()
        self.refresh_placeholder()

    def attachments(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for i in range(self.count()):
            value = self.itemData(i)
            if isinstance(value, dict):
                rows.append(dict(value))
        return rows

    def set_attachments(self, rows: list[dict[str, Any]]) -> None:
        self.clear()
        for row in list(rows or []):
            self.add_attachment(row)
        if self.count() <= 0:
            self.refresh_placeholder()

    def add_attachment(self, row: dict[str, Any] | Attachment) -> None:
        if self.count() == 1 and self.itemData(0) is None:
            self.clear()
        payload = row.to_dict() if isinstance(row, Attachment) else dict(row or {})
        name = str(payload.get('name') or payload.get('filename') or payload.get('path') or 'file')
        size = payload.get('size') or 0
        try:
            size_text = f' ({int(size)} bytes)' if int(size or 0) > 0 else ''
        except Exception:
            size_text = ''
        self.addItem(f'📎 {name}{size_text}', payload)
        self.setEnabled(True)

    def remove_current_attachment(self) -> dict[str, Any] | None:
        index = self.currentIndex()
        if index < 0:
            return None
        value = self.itemData(index)
        self.removeItem(index)
        if self.count() <= 0:
            self.refresh_placeholder()
        return dict(value) if isinstance(value, dict) else None

    def _remove_index(self, index) -> None:
        try:
            row = int(index.row())
        except Exception:
            row = self.currentIndex()
        if row < 0:
            return
        self.setCurrentIndex(row)
        self.remove_current_attachment()


__all__ = ['Attachment', 'AttachmentComboBox']

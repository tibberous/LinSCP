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
    recordException('classes/_attachments.py:38', None)
    sa_func = sa_select = None
import urllib.request, urllib.error, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from languages import CutiePyCoreString, CutiePyDictKey
from languages.dictionary import Dictionary, WordNet  # type: ignore[reportMissingImports]

EMPTY_STRING = CutiePyCoreString.EMPTY_STRING

_DICT_ALIAS_NAMES = ('ENABLED', 'SHORTCUT', 'REPLACEMENT', 'TYPE', 'LABEL', 'ROLE', 'SUMMARY', 'KEY', 'VALUE', 'DETAILS', 'CONTENT', 'TEXT', 'PROVIDER', 'NAME', 'ID', 'MESSAGE', 'COLOR', 'PENDING', 'TITLE', 'CALLBACK')
(DICT_ENABLED, DICT_SHORTCUT, DICT_REPLACEMENT, DICT_TYPE, DICT_LABEL, DICT_ROLE, DICT_SUMMARY, DICT_KEY, DICT_VALUE, DICT_DETAILS, DICT_CONTENT, DICT_TEXT, DICT_PROVIDER, DICT_NAME, DICT_ID, DICT_MESSAGE, DICT_COLOR, DICT_PENDING, DICT_TITLE, DICT_CALLBACK) = (getattr(CutiePyDictKey, _name) for _name in _DICT_ALIAS_NAMES)




class Attachments:
    class Attachment:
        kind: str = 'file'
        name: str = 'file'
        mime: str = EMPTY_STRING


    @dataclass
    class ImageAttachment(Attachment):
        data: bytes = b''
        width: int = 0
        height: int = 0


    @dataclass
    class PdfAttachment(Attachment):
        data: bytes = b''
        pageCount: int = 0


    @dataclass
    class AttachmentItem:
        kind: str = 'file'
        name: str = 'file'
        mime: str = EMPTY_STRING
        data: object = None
        path: str = EMPTY_STRING
        size: int = 0

        def toDict(self):
            payload = {CutiePyDictKey.KIND: self.kind, DICT_NAME: self.name, CutiePyDictKey.MIME: self.mime}
            if self.data is not None:
                payload['data'] = self.data
            if self.path:
                payload['path'] = self.path
            if self.size:
                payload['size'] = int(self.size)
            return payload


    @dataclass
    class AttachmentBundle:
        items: list = field(default_factory=list)

        def toRequestPayload(self):
            return [item.toDict() if hasattr(item, 'toDict') else dict(item) for item in self.items]


    class AttachmentTypeClassifier:
        @classmethod
        def classify(cls, item: dict) -> str:
            mime = str((item or {}).get('mime', EMPTY_STRING) or EMPTY_STRING).strip().lower()
            name = str((item or {}).get(DICT_NAME, EMPTY_STRING) or EMPTY_STRING).strip().lower()
            if mime.startswith('image/') or name.endswith(('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp')):
                return 'image'
            return str((item or {}).get('kind', EMPTY_STRING) or 'file')


    class AttachmentBroker:
        def __init__(self, app):
            self.app = app
            self.typeClassifier = Attachments.AttachmentTypeClassifier()

        def normalizeItem(self, item):
            if item is None:
                return None
            if isinstance(item, Attachments.AttachmentItem):
                return item
            if not isinstance(item, dict):
                return None
            data = item.get('data')
            path = str(item.get('path', EMPTY_STRING) or EMPTY_STRING)
            size = 0
            try:
                if isinstance(data, (bytes, bytearray, memoryview)):
                    size = len(data)
                elif path and Path(path).exists():
                    size = int(Path(path).stat().st_size)
            except Exception:
                recordException('classes/_attachments.py:135', None)
                size = 0
            return Attachments.AttachmentItem(
                kind=self.typeClassifier.classify(item),
                name=str(item.get(DICT_NAME, 'file') or 'file'),
                mime=str(item.get('mime', EMPTY_STRING) or EMPTY_STRING),
                data=data,
                path=path,
                size=size,
            )

        def normalizeAttachments(self, attachments):
            bundle = Attachments.AttachmentBundle()
            for item in list(attachments or []):
                normalized = self.normalizeItem(item)
                if normalized is not None:
                    bundle.items.append(normalized)
            return bundle.toRequestPayload()

    class FileAttachment:
        filename: str
        data: bytes = b''
        source: str = EMPTY_STRING
        mimeType: str = EMPTY_STRING

        @classmethod
        def fromValue(cls, value, source: str = EMPTY_STRING):
            if isinstance(value, cls):
                item = value
                if source and not item.source:
                    item.source = source
                if not item.mimeType:
                    item.mimeType = str(mimetypes.guess_type(item.filename or EMPTY_STRING)[0] or EMPTY_STRING)
                return item
            if isinstance(value, dict):
                filename = str(value.get('filename') or value.get(DICT_NAME) or 'output.bin')
                data = value.get('data') or value.get('bytes') or b''
                mimeType = str(value.get('mime_type') or value.get('mimeType') or mimetypes.guess_type(filename)[0] or EMPTY_STRING)
                return cls(filename=filename, data=data or b'', source=str(value.get('source') or source or EMPTY_STRING), mimeType=mimeType)
            if isinstance(value, (list, tuple)):
                parts = list(value)
                filename = str(parts[0] or 'output.bin') if parts else 'output.bin'
                data = parts[1] if len(parts) > 1 else b''
                return cls(filename=filename, data=data or b'', source=source, mimeType=str(mimetypes.guess_type(filename)[0] or EMPTY_STRING))
            filename = str(getattr(value, 'filename', EMPTY_STRING) or getattr(value, DICT_NAME, EMPTY_STRING) or 'output.bin')
            data = getattr(value, 'data', None)
            mimeType = str(getattr(value, 'mimeType', EMPTY_STRING) or mimetypes.guess_type(filename)[0] or EMPTY_STRING)
            return cls(filename=filename, data=data or b'', source=source, mimeType=mimeType)

        def isPdf(self) -> bool:
            lowerName = str(self.filename or EMPTY_STRING).lower()
            return lowerName.endswith('.pdf') or str(self.mimeType or EMPTY_STRING).lower() == 'application/pdf'


    @dataclass
    class ReceivedFile:
        attachment: FileAttachment
        receivedAt: float = field(default_factory=time.time)
        delivered: bool = False
        deliveryPath: str = EMPTY_STRING


    @dataclass
    class PdfPayload:
        filename: str
        data: bytes = b''
        title: str = EMPTY_STRING
        source: str = EMPTY_STRING

        def viewerTitle(self) -> str:
            label = self.filename or 'document.pdf'
            prefix = f'{self.source} — ' if self.source else EMPTY_STRING
            return self.title or f'{prefix}PDF — {label}'


    @dataclass
    class JSFile:
        filename: str
        source: str
        version: str = EMPTY_STRING

        def toBytes(self, encoding: str = 'utf-8') -> bytes:
            return str(self.source or EMPTY_STRING).encode(encoding, 'replace')


    @dataclass
    class SnapshotTarget:
        filename: str
        md5: str = EMPTY_STRING
        saved: bool = False
        skippedReason: str = EMPTY_STRING


    class AttachmentDeliveryService:
        def __init__(self, app):
            self.app = app

        def normalizeAttachments(self, files, source: str = EMPTY_STRING) -> list[FileAttachment]:
            normalized = []
            for item in list(files or []):
                try:
                    normalized.append(FileAttachment.fromValue(item, source=source))
                except Exception as error:
                    recordException('classes/_attachments.py:237', error)
                    warnRuntime('NormalizeAttachments', error)
            return normalized

        def deliverAttachment(self, attachment: FileAttachment) -> bool:
            app = self.app
            try:
                if attachment.isPdf():
                    payload = PdfPayload(filename=attachment.filename, data=attachment.data or b'', source=attachment.source or EMPTY_STRING)
                    app.openPdfBytes(payload.data, filename=payload.filename, source=payload.source)
                    return True
                return bool(app.saveGeneratedFile(attachment.filename, attachment.data or b''))
            except Exception as error:
                recordException('classes/_attachments.py:249', error)
                warnRuntime('DeliverAttachment', error)
                return False

        def deliverAttachments(self, files, source: str = EMPTY_STRING) -> list[ReceivedFile]:
            delivered = []
            for attachment in self.normalizeAttachments(files, source=source):
                received = ReceivedFile(attachment=attachment)
                received.delivered = self.deliverAttachment(attachment)
                delivered.append(received)
            return delivered


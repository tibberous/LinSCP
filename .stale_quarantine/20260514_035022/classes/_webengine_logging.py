#!/usr/bin/env python3
from __future__ import annotations

"""Shared Qt WebEngine diagnostics for CutiePy.

Every QWebEnginePage subclass should call these helpers so JavaScript console
errors and renderer/load failures land in the root debug.log.  This file is
stdlib-only on purpose so it can be imported from PySide6 or PyQt6 surfaces.
"""

import datetime
import os
import sys
import traceback
from pathlib import Path
from typing import Any


def project_root() -> Path:
    raw = str(os.environ.get("CUTIEPY_ROOT_DIR") or os.environ.get("CUTIEPY_BASE_DIR") or "").strip()
    if raw:
        try:
            return Path(raw).expanduser().resolve()
        except Exception:
            pass
    return Path(__file__).resolve().parents[1]


def debug_log_path() -> Path:
    raw = str(os.environ.get("CUTIEPY_DEBUG_LOG_PATH") or os.environ.get("CUTIEPY_RUNTIME_LOG_PATH") or os.environ.get("TRIO_DEBUG_LOG_PATH") or "").strip()
    if raw:
        try:
            return Path(raw).expanduser().resolve()
        except Exception:
            pass
    return project_root() / "debug.log"


def append_debug_log(line: str) -> None:
    text = str(line or "").rstrip("\r\n")
    if not text:
        return
    try:
        path = debug_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", errors="replace") as handle:
            handle.write(text + "\n")
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except Exception:
                pass
    except Exception:
        # Logging must never break the page that is already reporting a web error.
        pass


def _enum_name(value: Any) -> str:
    try:
        name = getattr(value, "name", None)
        if name:
            return str(name)
    except Exception:
        pass
    try:
        return str(int(value))
    except Exception:
        return str(value)


def console_level_name(level: Any) -> str:
    text = _enum_name(level)
    lowered = text.lower()
    if "error" in lowered:
        return "ERROR"
    if "warning" in lowered or "warn" in lowered:
        return "WARNING"
    if "info" in lowered:
        return "INFO"
    return text.upper() if text else "LOG"


def message_kind(message: str = "", source_id: str = "") -> str:
    payload = f"{source_id or ''} {message or ''}".strip().lower()
    if any(token in payload for token in ("javascript", ".js", " uncaught ", "syntaxerror", "referenceerror", "typeerror", "[js", "[js-stack", "[js-promise")):
        return "JS"
    if any(token in payload for token in ("css", ".css")):
        return "CSS"
    if any(token in payload for token in ("<svg", " svg ", ".svg")):
        return "SVG"
    if any(token in payload for token in ("xml", ".xml")):
        return "XML"
    if any(token in payload for token in ("html", ".html", "<!doctype", "<body", "<div")):
        return "HTML"
    return "WEB"


def webengine_log(surface: str, event: str, message: str = "", *, source_id: str = "", line_number: int | None = None, level: Any = None, detail: str = "") -> str:
    timestamp = datetime.datetime.now().isoformat(timespec="seconds")
    level_text = f" level={console_level_name(level)}" if level is not None else ""
    source_text = f" source={source_id}" if source_id else ""
    line_text = f" line={int(line_number or 0)}" if line_number is not None else ""
    detail_text = f" {detail}" if detail else ""
    rendered = f"[{timestamp}] [WEBENGINE:{str(event or 'WEB').upper()}] surface={surface or 'WebEngine'}{level_text}{source_text}{line_text} {message or ''}{detail_text}".rstrip()
    append_debug_log(rendered)
    if str(os.environ.get("CUTIEPY_WEBENGINE_ECHO_STDERR") or "").strip().lower() in {"1", "true", "yes", "on"}:
        try:
            print(rendered, file=sys.stderr, flush=True)
        except Exception:
            pass
    return rendered


def log_console(surface: str, level: Any, message: str, line_number: int, source_id: str) -> str:
    return webengine_log(surface, message_kind(message, source_id), str(message or ""), source_id=str(source_id or ""), line_number=int(line_number or 0), level=level)


def log_load_finished(surface: str, ok: Any) -> None:
    if not bool(ok):
        webengine_log(surface, "LOAD", "loadFinished returned false")


def log_loading_changed(surface: str, loading_info: Any) -> None:
    try:
        error_string = str(getattr(loading_info, "errorString", lambda: "")() or "")
        status = str(getattr(loading_info, "status", lambda: "")() or "")
        url_obj = getattr(loading_info, "url", lambda: None)()
        url = ""
        try:
            url = str(url_obj.toString()) if url_obj is not None else ""
        except Exception:
            url = str(url_obj or "")
        if error_string:
            webengine_log(surface, "LOAD", error_string, detail=f"status={status} url={url}".strip())
    except Exception as error:
        webengine_log(surface, "LOAD", f"loadingChanged handler failed: {type(error).__name__}: {error}", detail=traceback.format_exc(limit=4))


def log_render_terminated(surface: str, termination_status: Any, exit_code: Any) -> None:
    webengine_log(surface, "RENDER", "render process terminated", detail=f"status={_enum_name(termination_status)} exitCode={exit_code}")


def log_certificate_error(surface: str, certificate_error: Any) -> None:
    description = ""
    url = ""
    err_type = ""
    try:
        description = str(getattr(certificate_error, "description", lambda: "")() or "")
    except Exception:
        pass
    try:
        url_obj = getattr(certificate_error, "url", lambda: None)()
        url = str(url_obj.toString()) if url_obj is not None else ""
    except Exception:
        pass
    try:
        err_type = _enum_name(getattr(certificate_error, "type", lambda: "")())
    except Exception:
        pass
    webengine_log(surface, "CERT", description or "certificate error", detail=f"type={err_type} url={url}".strip())

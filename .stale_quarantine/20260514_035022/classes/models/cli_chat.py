#!/usr/bin/env python3
from __future__ import annotations

"""Shared GUI fallback wrapper for the proven ``start.py --chat`` path."""

import os
import re
import subprocess
from classes._process import lifecycleSubprocessRun
import sys
from pathlib import Path
from typing import Any

EMPTY = ""

_FAILURE_TOKENS = (
    "runtimeerror:", "traceback", "http 400", "http 401", "http 403", "http 404",
    "http 408", "http 409", "http 429", "http 500", "http 502", "http 503", "http 504",
    "auth", "unauthorized", "forbidden", "timeout", "timed out", "connection reset",
    "connection refused", "api key is not configured", "not configured", "request failed",
)


def normalize_gui_provider(provider: str) -> str:
    text = str(provider or EMPTY).strip().lower().replace("_", "-")
    aliases = {
        "chatgtp": "openai", "chatgpt": "openai", "gpt": "openai", "openai": "openai",
        "azureopenai": "azure", "azure-openai": "azure", "copilot": "azure", "azure": "azure",
        "anthropic": "claude", "claude": "claude",
        "google": "gemini", "gemini": "gemini",
        "ollama": "ollama",
        "xai": "grok", "grok": "grok",
    }
    return aliases.get(text, text or "openai")


def chat_failure_text(error: object = None, *, status: object = None, body: object = None) -> str:
    pieces = [str(error or EMPTY), str(status or EMPTY), str(body or EMPTY)]
    return "\n".join(piece for piece in pieces if piece).strip()


def is_chat_failure(error: object = None, *, status: object = None, body: object = None) -> bool:
    try:
        if status is not None and str(status).strip():
            value = int(float(str(status).strip()))
            if value == 0 or value >= 400:
                return True
    except Exception:
        pass
    text = chat_failure_text(error, status=status, body=body).lower()
    if not text:
        return False
    return any(token in text for token in _FAILURE_TOKENS)


def build_start_chat_command(root_dir: str | os.PathLike[str], provider: str, model: str, message: str) -> list[str]:
    root = Path(root_dir).expanduser().resolve()
    start_py = root / "start.py"
    provider_key = normalize_gui_provider(provider)
    cmd = [sys.executable, str(start_py), "--chat", provider_key]
    model_text = str(model or EMPTY).strip()
    if model_text:
        cmd.append(model_text)
    cmd.append(str(message or EMPTY))
    return cmd


def extract_assistant_text(output: str) -> str:
    text = str(output or EMPTY).replace("\r\n", "\n")
    if not text.strip():
        return EMPTY
    # runCliChat prints an ASSISTANT block between separator lines. Prefer that.
    matches = list(re.finditer(r"(?:^|\n)ASSISTANT:\s*\n(?P<body>.*?)(?:\n[─\-]{12,}|\Z)", text, flags=re.DOTALL))
    if matches:
        body = matches[-1].group("body").strip()
        if body:
            return body
    # Fallback: strip noisy request/response trace blocks, keep tail text.
    lines = [line.rstrip() for line in text.splitlines()]
    useful: list[str] = []
    skip_prefixes = (
        "[chat]", "[TRACE:", "[WARN:", "REQUEST  ->", "RESPONSE  <-", "Headers:", "Body:", "Using:",
    )
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("─"):
            continue
        if any(stripped.startswith(prefix) for prefix in skip_prefixes):
            continue
        if stripped.startswith("{") or stripped.startswith("}") or stripped.startswith('"'):
            continue
        useful.append(line)
    return "\n".join(useful[-20:]).strip() or text.strip()


def run_start_chat_fallback(
    root_dir: str | os.PathLike[str],
    provider: str,
    model: str,
    message: str,
    *,
    timeout: float = 360.0,
    trace=None,
) -> dict[str, Any]:
    cmd = build_start_chat_command(root_dir, provider, model, message)
    env = dict(os.environ)
    env.setdefault("CUTIEPY_CHAT_FALLBACK", "1")
    env.setdefault("CUTIEPY_ROOT_DIR", str(Path(root_dir).expanduser().resolve()))
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONUNBUFFERED", "1")
    if callable(trace):
        try:
            trace("[TRACE:chat-fallback] running " + " ".join(repr(part) for part in cmd))
        except Exception:
            pass
    try:
        completed = lifecycleSubprocessRun(
            cmd,
            cwd=str(Path(root_dir).expanduser().resolve()),
            env=env,
            text=True,
            encoding="utf-8",
            errors="replace",
            input="",
            capture_output=True,
            timeout=float(timeout or 360.0),
            check=False,
        )
        stdout = str(completed.stdout or EMPTY)
        stderr = str(completed.stderr or EMPTY)
        combined = (stdout + ("\n" + stderr if stderr else "")).strip()
        reply = extract_assistant_text(stdout) or extract_assistant_text(combined)
        ok = int(completed.returncode or 0) == 0 and bool(reply.strip()) and not is_chat_failure(stderr or stdout)
        return {
            "ok": ok,
            "returncode": int(completed.returncode or 0),
            "reply": reply,
            "stdout": stdout,
            "stderr": stderr,
            "command": cmd,
            "error": EMPTY if ok else (stderr.strip() or f"start.py --chat exited {completed.returncode}"),
        }
    except Exception as error:
        return {
            "ok": False,
            "returncode": -1,
            "reply": EMPTY,
            "stdout": EMPTY,
            "stderr": f"{type(error).__name__}: {error}",
            "command": cmd,
            "error": f"{type(error).__name__}: {error}",
        }


__all__ = [
    "normalize_gui_provider",
    "is_chat_failure",
    "chat_failure_text",
    "build_start_chat_command",
    "extract_assistant_text",
    "run_start_chat_fallback",
]

#!/usr/bin/env python3
from __future__ import annotations

"""Compatibility shim for debugger-safe provider/model classes.

The reusable model core now lives in classes.models, split by provider so each
model/provider class can be imported independently. This module intentionally
stays as a thin import surface for older start.py / tool callers.
"""

from classes.models import *  # noqa: F401,F403

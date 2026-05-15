#!/usr/bin/env python3
from __future__ import annotations

"""CutiePy split modules package.

Keep package import side-effect free. Individual modules import exception
recording/debugger helpers explicitly when they need them; root models.py imports
classes.models for debugger-safe --chat and should not trigger DB/Qt/bootstrap
side effects through package initialization.
"""

__all__: list[str] = []

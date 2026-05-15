from __future__ import annotations
import itertools, threading
from dataclasses import dataclass
from typing import Any, Callable
try:
    from classes.ExceptionRecorder import recordException
except Exception:
    def recordException(context: str, error=None, **kwargs) -> int: return 0
@dataclass(frozen=True)
class EventToken:
    id: int
class Event:
    _ids = itertools.count(1)
    def __init__(self, name: str = "event") -> None:
        self.name = str(name or "event"); self._handlers: dict[int, Callable[..., Any]] = {}; self._lock = threading.RLock()
    def connect(self, handler: Callable[..., Any]) -> EventToken:
        token = EventToken(next(self._ids))
        with self._lock: self._handlers[token.id] = handler
        return token
    def disconnect(self, token_or_handler) -> None:
        with self._lock:
            if isinstance(token_or_handler, EventToken): self._handlers.pop(token_or_handler.id, None); return
            for key, value in list(self._handlers.items()):
                if value is token_or_handler: self._handlers.pop(key, None)
    def emit(self, *args: Any, **kwargs: Any) -> list[Any]:
        with self._lock: handlers = list(self._handlers.values())
        results=[]
        for handler in handlers:
            try: results.append(handler(*args, **kwargs))
            except Exception as error: recordException(f"classes/Event.py:{self.name}", error, handled=True)
        return results
    __call__ = emit

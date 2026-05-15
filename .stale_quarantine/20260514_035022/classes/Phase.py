from __future__ import annotations
import time
from dataclasses import dataclass, field
from typing import Callable
try:
    from classes.ExceptionRecorder import recordException
except Exception:
    def recordException(context: str, error=None, **kwargs) -> int: return 0
@dataclass
class Phase:
    name: str; callback: Callable[[], object] | None = None; delay_ms: int = 0; ttl_seconds: float = 10.0; verify: Callable[[], bool] | None = None
    started_at: float = field(default=0.0, init=False); finished_at: float = field(default=0.0, init=False); success: bool = field(default=False, init=False); error: str = field(default='', init=False)
    def run(self) -> bool:
        self.started_at=time.monotonic()
        try:
            if self.delay_ms>0: time.sleep(float(self.delay_ms)/1000.0)
            if self.callback is not None: self.callback()
            self.success=bool(self.verify()) if self.verify is not None else True
        except Exception as error:
            self.error=f'{type(error).__name__}: {error}'; recordException(f'classes/Phase.py:{self.name}', error, handled=True); self.success=False
        finally: self.finished_at=time.monotonic()
        return self.success

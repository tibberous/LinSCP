from __future__ import annotations
import queue as _queue, threading
from typing import Callable
from classes.Phase import Phase
class Queue:
    def __init__(self)->None: self._items:_queue.Queue[Phase]=_queue.Queue(); self._lock=threading.RLock(); self._running=False
    def add(self, phase: Phase|Callable[[],object], name: str|None=None)->Phase:
        item=phase if isinstance(phase,Phase) else Phase(name or getattr(phase,'__name__','callback'), phase); self._items.put(item); return item
    def drain(self, limit:int=100)->list[Phase]:
        done=[]
        with self._lock:
            self._running=True
            while len(done)<limit:
                try: item=self._items.get_nowait()
                except _queue.Empty: break
                item.run(); done.append(item)
            self._running=False
        return done
_DEFAULT_QUEUE=Queue()
def getQueue()->Queue: return _DEFAULT_QUEUE
def addToQueue(phase: Phase|Callable[[],object], name: str|None=None)->Phase: return _DEFAULT_QUEUE.add(phase,name)

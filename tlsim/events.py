"""Event-driven scheduler with a simulated clock, restartable timers, event log."""
import csv
import heapq
import itertools
from dataclasses import astuple, dataclass, fields
from typing import Callable, List, Optional


class Scheduler:
    """Runs callbacks in time order. Time jumps from event to event (in ms)."""

    def __init__(self, max_events: int = 400_000):
        self.now = 0.0
        self._heap = []
        self._ids = itertools.count()     # tie-breaker keeps FIFO order
        self._cancelled = set()
        self.max_events = max_events
        self.aborted = False

    def after(self, delay: float, fn: Callable, *args) -> int:
        event_id = next(self._ids)
        heapq.heappush(self._heap, (self.now + max(0.0, delay), event_id, fn, args))
        return event_id

    def cancel(self, event_id: int):
        self._cancelled.add(event_id)

    def run(self):
        count = 0
        while self._heap:
            t, event_id, fn, args = heapq.heappop(self._heap)
            if event_id in self._cancelled:
                self._cancelled.discard(event_id)
                continue
            count += 1
            if count > self.max_events:
                self.aborted = True
                return
            self.now = t
            fn(*args)


class Timer:
    """A countdown timer such as the retransmission timer."""

    def __init__(self, sched: Scheduler, callback: Callable):
        self.sched, self.callback = sched, callback
        self._id: Optional[int] = None

    @property
    def running(self) -> bool:
        return self._id is not None

    def start(self, duration: float):
        self.stop()
        self._id = self.sched.after(duration, self._fire)

    def stop(self):
        if self._id is not None:
            self.sched.cancel(self._id)
            self._id = None

    def _fire(self):
        self._id = None
        self.callback()


@dataclass
class LogRow:
    time: float
    node: str            # SENDER, NETWORK or RECEIVER
    action: str          # SEND RECV ACK NAK TIMEOUT RETRANSMIT DROP CORRUPT BUFFER DELIVER STATE
    seq: Optional[int]
    ack: Optional[int]
    window: str
    info: str


class EventLogger:
    COLUMNS = [f.name for f in fields(LogRow)]

    def __init__(self, sched: Scheduler):
        self.sched = sched
        self.rows: List[LogRow] = []

    def add(self, node, action, seq=None, ack=None, window="", info=""):
        self.rows.append(LogRow(round(self.sched.now, 3), node, action, seq, ack, window, info))

    def count(self, action, node=None) -> int:
        return sum(r.action == action and node in (None, r.node) for r in self.rows)

    def save_csv(self, path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(self.COLUMNS)
            w.writerows(astuple(r) for r in self.rows)

"""Sending and receiving application processes."""
import random
from typing import Callable, Optional

from .events import Scheduler


def make_data(size: int, seed: int) -> bytes:
    """Reproducible pseudo-file contents produced by the sending application."""
    return random.Random(f"file-{seed}").randbytes(size)


class ReceivingApp:
    """Receiver process that reads from a finite transport buffer.

    rate = 0 means the application reads instantly, so the buffer never fills.
    """

    def __init__(self, sched: Scheduler, capacity: int, rate: float, chunk: int,
                 on_read: Optional[Callable] = None):
        self.sched, self.capacity, self.rate, self.chunk = sched, capacity, rate, chunk
        self.on_read = on_read
        self.buffer = bytearray()        # in-order data waiting to be read
        self.received = bytearray()      # what the application has really got
        self.last_read_time = 0.0
        self._reading = False

    @property
    def free(self) -> int:
        return self.capacity - len(self.buffer)

    def offer(self, data: bytes, reserved: int = 0) -> bool:
        """Transport hands over in-order data. False means the buffer is full."""
        if len(data) > self.free - reserved:
            return False
        if self.rate == 0:
            self._consume(data)
            return True
        self.buffer += data
        self._schedule_read()
        return True

    def _consume(self, data):
        self.received += data
        self.last_read_time = self.sched.now

    def _schedule_read(self):
        if self.buffer and not self._reading:
            self._reading = True
            n = min(self.chunk, len(self.buffer))
            self.sched.after(n / self.rate, self._read, n)

    def _read(self, n):
        self._reading = False
        self._consume(self.buffer[:n])
        del self.buffer[:n]
        self._schedule_read()
        if self.on_read:
            self.on_read()

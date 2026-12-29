"""Unreliable one-way channel: loss, corruption, delay, reordering, bottleneck."""
import math
import random
from dataclasses import dataclass
from typing import Callable, List

from .config import SimConfig
from .events import EventLogger, Scheduler
from .segment import NAK, Segment


@dataclass
class PacketTrace:
    """One arrow of the packet timeline."""
    t_send: float
    t_arrive: float
    direction: str       # "data" (sender -> receiver) or "ack"
    label: str
    fate: str            # ok, lost, corrupt, overflow
    retransmit: bool
    length: int


class Channel:
    """Sender link -> optional bottleneck router -> propagation -> receiver.

    The bottleneck serves `capacity` segments per RTT and has a small drop-tail
    queue. Sending faster than it can serve fills the queue, then segments are
    dropped. That is how congestion loss arises.
    """

    def __init__(self, sched: Scheduler, log: EventLogger, rng: random.Random,
                 cfg: SimConfig, direction: str, deliver: Callable[[Segment], None],
                 traces: List[PacketTrace]):
        self.sched, self.log, self.rng, self.cfg = sched, log, rng, cfg
        self.direction, self.deliver, self.traces = direction, deliver, traces
        forward = direction == "data"
        self.p_loss = cfg.loss if forward else cfg.ack_loss
        self.p_corrupt = cfg.corrupt if forward else cfg.ack_corrupt
        self.service = cfg.rtt / cfg.capacity if (forward and cfg.capacity) else 0.0
        self.link_free = 0.0
        self.router_free = 0.0
        self.last_arrival = 0.0
        self.lost_data = self.overflow_data = self.corrupt_data = 0

    def send(self, seg: Segment, retransmit: bool = False):
        cfg, is_data = self.cfg, seg.length > 0
        start = max(self.sched.now, self.link_free)
        t = start + cfg.tx_time(seg.header_size + seg.length)
        self.link_free = t
        label = self._label(seg)

        # Draw the random numbers in a fixed order so a seed is reproducible.
        lost = self.rng.random() < self.p_loss
        corrupt = self.rng.random() < self.p_corrupt
        reordered = self.rng.random() < cfg.reorder
        jitter = self.rng.uniform(0, cfg.jitter) if cfg.jitter else 0.0

        if self.service:
            waiting = math.ceil(max(0.0, self.router_free - t) / self.service - 1e-9)
            if waiting > cfg.queue:
                self.overflow_data += is_data
                self._gone(seg, start, t, label, "overflow", retransmit,
                           "bottleneck queue full (congestion)")
                return
            t = self.router_free = max(t, self.router_free) + self.service

        arrival = t + cfg.delay + jitter
        if lost:
            self.lost_data += is_data
            self._gone(seg, start, arrival, label, "lost", retransmit, "lost in channel")
            return
        if reordered:
            arrival += self.rng.uniform(0.3, 1.0) * cfg.delay    # may be overtaken
        else:
            arrival = max(arrival, self.last_arrival)            # otherwise FIFO
            self.last_arrival = arrival

        out = seg.copy()
        if corrupt:
            self.corrupt_data += is_data
            self._flip_bit(out)
            self.log.add("NETWORK", "CORRUPT", seg.seq, seg.ack, "",
                         f"{label}: bit error injected")
        self.traces.append(PacketTrace(start, arrival, self.direction, label,
                                       "corrupt" if corrupt else "ok", retransmit, seg.length))
        self.sched.after(arrival - self.sched.now, self.deliver, out)

    def _gone(self, seg, start, t_end, label, fate, retransmit, why):
        self.traces.append(PacketTrace(start, t_end, self.direction, label, fate,
                                       retransmit, seg.length))
        self.log.add("NETWORK", "DROP", seg.seq, seg.ack, "", f"{label}: {why}")

    def _flip_bit(self, seg: Segment):
        """Flip one random bit in the payload, or in the ACK number if no payload."""
        if seg.payload:
            data = bytearray(seg.payload)
            data[self.rng.randrange(len(data))] ^= 1 << self.rng.randrange(8)
            seg.payload = bytes(data)
        else:
            seg.ack ^= 1 << self.rng.randrange(16)

    @staticmethod
    def _label(seg: Segment) -> str:
        if seg.length:
            return f"pkt {seg.seq}"
        if seg.has(NAK):
            return "NAK"
        if seg.flag_text in ("ACK", "-"):
            return f"ACK {seg.ack}"
        return seg.flag_text

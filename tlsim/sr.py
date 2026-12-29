"""Selective Repeat: individual ACKs, one timer per packet, receiver buffering."""
from typing import Dict

from .base import ProtocolSim
from .config import ConfigError
from .events import Timer
from .segment import ACK


class SRSim(ProtocolSim):
    name = "Selective Repeat"

    def __init__(self, cfg, data=None):
        super().__init__(cfg, data)
        self.N, self.space = cfg.window, cfg.seq_space
        if 2 * self.N > self.space:
            raise ConfigError("Selective Repeat needs window <= half of the sequence space")
        self.base = self.next = 0
        self.acked = set()
        self.timers: Dict[int, Timer] = {}
        self.rto = cfg.auto_timeout(self.N)
        self.rcv_base = 0
        self.held: Dict[int, bytes] = {}      # out-of-order packets kept by the receiver

    def finished(self):
        return self.base >= len(self.chunks)

    def window_text(self):
        last = min(self.base + self.N, len(self.chunks)) - 1
        return f"[{self.base}..{last}] next={self.next}" if last >= self.base else "done"

    def start(self):
        self.fill_window()

    def fill_window(self):
        while self.next < min(self.base + self.N, len(self.chunks)):
            i = self.next
            self.next += 1
            self.timers[i] = Timer(self.sched, lambda i=i: self.on_timeout(i))
            self.transmit(i)

    def transmit(self, i, retransmit=False):
        self.send_data(i % self.space, self.chunks[i], retransmit, f"packet #{i}")
        self.timers[i].start(self.rto)

    def on_timeout(self, i):
        self.log.add("SENDER", "TIMEOUT", i % self.space, None, self.window_text(),
                     f"only packet #{i} is resent")
        self.transmit(i, True)

    def on_feedback(self, seg):
        if not seg.is_valid():
            self.log.add("SENDER", "DROP", None, seg.ack, self.window_text(), "corrupted ACK ignored")
            return
        i = self.base + (seg.ack - self.base) % self.space
        if i >= self.next or i in self.acked:
            self.log.add("SENDER", "RECV", None, seg.ack, self.window_text(), "duplicate ACK ignored")
            return
        self.acked.add(i)
        self.timers.pop(i).stop()
        while self.base in self.acked:
            self.acked.discard(self.base)
            self.base += 1
        self.log.add("SENDER", "RECV", None, seg.ack, self.window_text(), f"packet #{i} acknowledged")
        self.fill_window()

    # receiver -------------------------------------------------------------
    def rcv_text(self):
        return f"rcv [{self.rcv_base}..{self.rcv_base + self.N - 1}]"

    def ack(self, seq, info):
        self.send_feedback(seq, ACK, info=info, window=self.rcv_text())

    def on_data(self, seg):
        if not seg.is_valid():
            self.log.add("RECEIVER", "DROP", seg.seq, None, self.rcv_text(), "checksum error")
            return
        offset = (seg.seq - self.rcv_base) % self.space
        if offset >= self.N:
            # Already delivered. Its ACK was lost, so acknowledge again.
            self.log.add("RECEIVER", "DROP", seg.seq, None, self.rcv_text(), "duplicate of delivered packet")
            self.ack(seg.seq, "ACK again")
            return
        i = self.rcv_base + offset
        if i in self.held:
            self.log.add("RECEIVER", "DROP", seg.seq, None, self.rcv_text(), "duplicate of buffered packet")
            self.ack(seg.seq, "ACK again")
            return
        held_bytes = sum(map(len, self.held.values()))
        if offset > 0:
            # Keep one MSS free so the missing packet can always be accepted.
            if self.app.free < held_bytes + seg.length + self.cfg.mss:
                self.buffer_drops += 1
                self.log.add("RECEIVER", "DROP", seg.seq, None, self.rcv_text(), "receiver buffer full")
                return
            self.held[i] = seg.payload
            self.log.add("RECEIVER", "BUFFER", seg.seq, None, self.rcv_text(),
                         f"packet #{i} waits for #{self.rcv_base}")
        else:
            if not self.deliver(seg.payload, seg.seq, reserved=held_bytes):
                return
            self.rcv_base += 1
            while self.rcv_base in self.held:
                self.deliver(self.held.pop(self.rcv_base), self.rcv_base % self.space)
                self.rcv_base += 1
        self.ack(seg.seq, "individual ACK")

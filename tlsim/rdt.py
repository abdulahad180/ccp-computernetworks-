"""Stop-and-wait reliable data transfer, RDT 1.0 to RDT 3.0.

Every version adds one mechanism to fix a flaw in the previous one:
    1.0  nothing (assumes a perfect channel)
    2.0  checksum + ACK/NAK        (fails when an ACK is corrupted)
    2.1  + sequence numbers 0/1    (handles corrupted ACK/NAK)
    2.2  - NAK, uses duplicate ACK (same power, simpler)
    3.0  + timer                   (handles loss)
"""
from .base import ProtocolSim
from .events import Timer
from .segment import ACK, NAK


class RDT10(ProtocolSim):
    name = "RDT 1.0"

    def start(self):
        for i, chunk in enumerate(self.chunks):
            self.send_data(i, chunk, info="channel is assumed perfect")

    def on_data(self, seg):
        self.log.add("RECEIVER", "RECV", seg.seq, None, "", "no checksum check in RDT 1.0")
        self.deliver(seg.payload, seg.seq)


class StopAndWait(ProtocolSim):
    """Common sender: one outstanding packet at a time."""

    def __init__(self, cfg, data=None):
        super().__init__(cfg, data)
        self.i = 0                # index of the packet being sent
        self.expected = 0         # receiver: expected 0/1 sequence number

    def start(self):
        self.transmit()

    def finished(self):
        return self.i >= len(self.chunks)

    def seq(self):
        return self.i % 2

    def window_text(self):
        return f"packet {self.i + 1}/{len(self.chunks)}"

    def transmit(self, retransmit=False, why=""):
        self.send_data(self.seq(), self.chunks[self.i], retransmit,
                       why or f"wait for ACK of packet {self.i + 1}")

    def advance(self):
        self.i += 1
        if not self.finished():
            self.transmit()

    def got(self, seg, info=""):
        self.log.add("SENDER", "RECV", None, seg.ack, self.window_text(), info)


class RDT20(StopAndWait):
    name = "RDT 2.0"

    def __init__(self, cfg, data=None):
        super().__init__(cfg, data)
        self.accepted = 0

    def seq(self):
        return 0                  # RDT 2.0 has no sequence numbers

    def on_data(self, seg):
        if not seg.is_valid():
            self.log.add("RECEIVER", "DROP", None, None, "", "checksum error")
            self.send_feedback(0, NAK, "NAK", "please resend")
        elif self.deliver(seg.payload, seg.seq):
            self.accepted += 1
            if self.accepted == self.i + 2:
                self.notes.append(f"FLAW: packet {self.i + 1} was delivered twice, because the "
                                  "receiver cannot recognise a duplicate without sequence numbers.")
                self.accepted -= 1
            self.send_feedback(0, ACK, info="received correctly")
        else:
            self.send_feedback(0, NAK, "NAK", "no buffer space")

    def on_feedback(self, seg):
        if not seg.is_valid():
            self.got(seg, "ACK/NAK is corrupted: was it ACK or NAK? Resend and hope")
            self.transmit(True, "resend after corrupted ACK/NAK (may create a duplicate)")
        elif seg.has(NAK):
            self.got(seg, "NAK")
            self.transmit(True, "resend after NAK")
        else:
            self.got(seg, "ACK")
            self.advance()


class RDT21(StopAndWait):
    name = "RDT 2.1"

    def on_data(self, seg):
        if not seg.is_valid():
            self.log.add("RECEIVER", "DROP", seg.seq, None, f"expect {self.expected}", "checksum error")
            self.send_feedback(0, NAK, "NAK", "please resend")
        elif seg.seq != self.expected:
            self.log.add("RECEIVER", "DROP", seg.seq, None, f"expect {self.expected}", "duplicate discarded")
            self.send_feedback(seg.seq, ACK, info="ACK again for the duplicate")
        elif self.deliver(seg.payload, seg.seq):
            self.expected ^= 1
            self.send_feedback(seg.seq, ACK, info="received correctly")
        else:
            self.send_feedback(0, NAK, "NAK", "no buffer space")

    def on_feedback(self, seg):
        if not seg.is_valid():
            self.got(seg, "corrupted ACK/NAK")
            self.transmit(True, "resend; the sequence number makes a duplicate harmless")
        elif seg.has(NAK):
            self.got(seg, "NAK")
            self.transmit(True, "resend after NAK")
        else:
            self.got(seg, "ACK")
            self.advance()


class RDT22(StopAndWait):
    name = "RDT 2.2"

    def on_data(self, seg):
        last_good = self.expected ^ 1
        if not seg.is_valid():
            self.log.add("RECEIVER", "DROP", seg.seq, None, f"expect {self.expected}", "checksum error")
            self.send_feedback(last_good, ACK, info="duplicate ACK replaces NAK")
        elif seg.seq != self.expected:
            self.log.add("RECEIVER", "DROP", seg.seq, None, f"expect {self.expected}", "duplicate discarded")
            self.send_feedback(last_good, ACK, info="ACK again for the duplicate")
        elif self.deliver(seg.payload, seg.seq):
            self.expected ^= 1
            self.send_feedback(seg.seq, ACK, info="received correctly")
        else:
            self.send_feedback(last_good, ACK, info="no buffer space")

    def on_feedback(self, seg):
        if not seg.is_valid():
            self.got(seg, "corrupted ACK")
            self.transmit(True, "resend after corrupted ACK")
        elif seg.ack != self.seq():
            self.got(seg, f"duplicate ACK, wanted {self.seq()}")
            self.transmit(True, "resend after duplicate ACK")
        else:
            self.got(seg, "ACK")
            self.advance()


class RDT30(RDT22):
    """Same receiver as RDT 2.2. The sender adds a countdown timer."""
    name = "RDT 3.0"

    def __init__(self, cfg, data=None):
        super().__init__(cfg, data)
        self.timer = Timer(self.sched, self.on_timeout)
        self.rto = cfg.auto_timeout(1)

    def transmit(self, retransmit=False, why=""):
        super().transmit(retransmit, why)
        self.timer.start(self.rto)

    def on_timeout(self):
        self.log.add("SENDER", "TIMEOUT", self.seq(), None, self.window_text(),
                     f"no ACK within {self.rto:.0f} ms")
        self.transmit(True, "resend after timeout")

    def on_feedback(self, seg):
        if self.finished():
            self.got(seg, "late ACK ignored, transfer is complete")
        elif not seg.is_valid():
            self.got(seg, "corrupted ACK ignored, the timer will handle it")
        elif seg.ack != self.seq():
            self.got(seg, "duplicate ACK ignored, the timer will handle it")
        else:
            self.got(seg, "ACK, stop timer")
            self.timer.stop()
            self.advance()

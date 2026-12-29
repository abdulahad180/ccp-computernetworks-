"""Go-Back-N: window of N, cumulative ACKs, one timer, no receiver buffering."""
from .base import ProtocolSim
from .config import ConfigError
from .events import Timer
from .segment import ACK


class GBNSim(ProtocolSim):
    name = "Go-Back-N"

    def __init__(self, cfg, data=None):
        super().__init__(cfg, data)
        self.N, self.space = cfg.window, cfg.seq_space
        if self.N > self.space - 1:
            raise ConfigError("Go-Back-N needs window <= sequence space - 1")
        # base, next and expected are unbounded counters; only their value
        # modulo the sequence space travels in the packets.
        self.base = self.next = 0
        self.expected = 0
        self.timer = Timer(self.sched, self.on_timeout)
        self.rto = cfg.auto_timeout(self.N)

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
            self.send_data(i % self.space, self.chunks[i], info=f"packet #{i}")
            if not self.timer.running:
                self.timer.start(self.rto)

    def on_timeout(self):
        self.log.add("SENDER", "TIMEOUT", self.base % self.space, None, self.window_text(),
                     f"go back to #{self.base}, resend {self.next - self.base} packet(s)")
        for i in range(self.base, self.next):
            self.send_data(i % self.space, self.chunks[i], True, f"packet #{i}")
        self.timer.start(self.rto)

    def on_feedback(self, seg):
        if not seg.is_valid():
            self.log.add("SENDER", "DROP", None, seg.ack, self.window_text(), "corrupted ACK ignored")
            return
        distance = (seg.ack - self.base) % self.space
        if distance >= self.next - self.base:
            self.log.add("SENDER", "RECV", None, seg.ack, self.window_text(), "duplicate ACK ignored")
            return
        self.base += distance + 1            # cumulative: everything up to ack is done
        self.log.add("SENDER", "RECV", None, seg.ack, self.window_text(), "cumulative ACK, window slides")
        if self.base == self.next:
            self.timer.stop()
        else:
            self.timer.start(self.rto)
        self.fill_window()

    # receiver -------------------------------------------------------------
    def on_data(self, seg):
        want = self.expected % self.space
        state = f"expect {want}"
        if not seg.is_valid():
            self.log.add("RECEIVER", "DROP", seg.seq, None, state, "checksum error")
        elif seg.seq != want:
            self.log.add("RECEIVER", "DROP", seg.seq, None, state, "out of order, discarded")
        elif self.deliver(seg.payload, seg.seq):
            self.expected += 1
        last_good = (self.expected - 1) % self.space
        self.send_feedback(last_good, ACK, window=f"expect {self.expected % self.space}",
                           info="cumulative ACK")

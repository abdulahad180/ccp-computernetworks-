"""All user-configurable parameters of one simulation run."""
from dataclasses import dataclass
from typing import Optional


class ConfigError(ValueError):
    """Raised when the user asks for an impossible configuration."""


@dataclass
class SimConfig:
    # application data
    size: int = 20000            # message / file size in bytes
    mss: int = 1000              # maximum payload bytes per segment
    # addressing
    src_ip: str = "10.0.0.1"
    dst_ip: str = "10.0.0.2"
    src_port: int = 5000
    dst_port: int = 80
    # network conditions (probabilities are 0..1, times are simulated ms)
    loss: float = 0.0            # data-direction loss
    corrupt: float = 0.0         # bit-error probability per segment
    ack_loss: float = 0.0        # loss in the receiver -> sender direction
    ack_corrupt: Optional[float] = None   # None = same as corrupt
    delay: float = 50.0          # one-way propagation delay
    jitter: float = 0.0          # extra random delay, 0..jitter
    reorder: float = 0.0         # probability a segment is overtaken
    bandwidth: float = 1.0       # sender link rate in Mbit/s
    capacity: int = 0            # bottleneck, segments per RTT (0 = unlimited)
    queue: Optional[int] = None  # bottleneck queue slots (None = automatic)
    # protocol parameters
    window: int = 4              # N for GBN / SR
    seq_space: Optional[int] = None       # None = smallest power of two >= 2N
    timeout: Optional[float] = None       # None = automatic
    ssthresh: int = 8            # initial TCP ssthresh in segments
    # receiver
    rcv_buffer: int = 65535      # receive buffer in bytes
    read_rate: float = 0.0       # application read speed, bytes/ms (0 = instant)
    seed: int = 1

    def __post_init__(self):
        if self.ack_corrupt is None:
            self.ack_corrupt = self.corrupt
        if self.queue is None:
            self.queue = max(2, self.capacity // 2)
        if self.seq_space is None:
            self.seq_space = 8
            while self.seq_space < 2 * self.window:
                self.seq_space *= 2
        self.validate()

    def validate(self):
        def need(ok, msg):
            if not ok:
                raise ConfigError(msg)
        need(self.size >= 1, "message size must be at least 1 byte")
        need(1 <= self.mss <= 65000, "MSS must be between 1 and 65000 bytes")
        for name in ("loss", "corrupt", "ack_loss", "ack_corrupt", "reorder"):
            need(0 <= getattr(self, name) <= 1, f"{name} must be between 0 and 1")
        for name in ("src_port", "dst_port"):
            need(0 < getattr(self, name) <= 65535, f"{name} must be 1..65535")
        need(self.delay > 0, "delay must be positive")
        need(self.jitter >= 0, "jitter cannot be negative")
        need(self.bandwidth > 0, "bandwidth must be positive")
        need(self.capacity >= 0, "capacity cannot be negative")
        need(self.queue >= 1, "queue must be at least 1")
        need(self.window >= 1, "window must be at least 1")
        need(self.ssthresh >= 1, "ssthresh must be at least 1 segment")
        need(self.timeout is None or self.timeout > 0, "timeout must be positive")
        need(self.read_rate >= 0, "read rate cannot be negative")
        need(self.mss <= self.rcv_buffer <= 65535,
             "receiver buffer must be between one MSS and 65535 bytes")

    @property
    def rtt(self) -> float:
        """Base round-trip propagation time."""
        return 2 * self.delay

    def tx_time(self, nbytes: int) -> float:
        """Milliseconds needed to put nbytes on the sender's link."""
        return nbytes * 8 / (self.bandwidth * 1000)

    def auto_timeout(self, window: int = 1) -> float:
        """Timeout that exceeds the worst-case RTT, plus a 50% margin."""
        if self.timeout is not None:
            return self.timeout
        worst = self.rtt + 2 * self.jitter + (window + 1) * self.tx_time(self.mss + 20)
        if self.reorder:
            worst += 2 * self.delay
        if self.capacity:
            worst += (self.queue + 1) * self.rtt / self.capacity
        return 1.5 * worst

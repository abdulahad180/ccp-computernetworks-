"""Performance measures computed from one finished run."""
from dataclasses import asdict, dataclass


@dataclass
class Metrics:
    protocol: str
    message_bytes: int
    message_segments: int      # segments needed if nothing went wrong
    segments_sent: int         # data segments sent, including retransmissions
    segments_delivered: int    # distinct data segments given to the application
    retransmissions: int
    control_sent: int          # ACK / NAK / SYN / FIN / probe segments
    lost: int                  # data segments lost at random in the channel
    overflow: int              # data segments dropped by the full bottleneck queue
    corrupted: int             # data segments damaged by bit errors
    buffer_drops: int          # data segments refused by a full receiver buffer
    loss_rate: float           # (lost + overflow) / segments_sent
    completion_ms: float       # last byte read by the receiving application
    throughput_kbps: float     # useful bits delivered / completion time
    efficiency: float          # useful payload bytes / total payload bytes sent
    delivery_ratio: float      # useful bytes / message bytes
    intact: bool               # received data == sent data, byte for byte

    def as_dict(self):
        return asdict(self)

    def report(self) -> str:
        rows = [
            ("Protocol", self.protocol),
            ("Message", f"{self.message_bytes} bytes in {self.message_segments} segments"),
            ("Data segments sent", self.segments_sent),
            ("Segments delivered", self.segments_delivered),
            ("Retransmissions", self.retransmissions),
            ("Control segments sent", self.control_sent),
            ("Lost / queue drop / corrupted", f"{self.lost} / {self.overflow} / {self.corrupted}"),
            ("Receiver buffer drops", self.buffer_drops),
            ("Loss rate", f"{self.loss_rate:.1%}"),
            ("Completion time", f"{self.completion_ms:.1f} ms (simulated)"),
            ("Throughput", f"{self.throughput_kbps:.1f} kbit/s"),
            ("Efficiency (useful/sent)", f"{self.efficiency:.1%}"),
            ("Delivery ratio", f"{self.delivery_ratio:.1%}"),
            ("Received data == sent data", "YES" if self.intact else "NO"),
        ]
        return "\n".join(f"  {k:<31}: {v}" for k, v in rows)

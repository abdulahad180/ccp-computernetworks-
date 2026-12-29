"""Shared plumbing: hosts, sockets, channels, application, logging and metrics.

Each protocol subclass only implements its own logic:
    start(), on_data(seg) at the receiver, on_feedback(seg) at the sender.
"""
import random
from dataclasses import dataclass, field
from typing import List, Optional

from .application import ReceivingApp, make_data
from .channel import Channel, PacketTrace
from .config import SimConfig
from .events import EventLogger, LogRow, Scheduler
from .metrics import Metrics
from .mux import Demultiplexer, Socket
from .segment import Segment, segment_message


@dataclass
class WindowSample:
    """TCP window state at one moment (bytes)."""
    time: float
    cwnd: float
    ssthresh: float
    rwnd: int
    in_flight: int
    event: str = ""        # "timeout", "fast retransmit", "stall", "resume" or ""


@dataclass
class Result:
    config: SimConfig
    metrics: Metrics
    log: EventLogger
    packets: List[PacketTrace]
    sent: bytes
    received: bytes
    notes: List[str] = field(default_factory=list)
    windows: List[WindowSample] = field(default_factory=list)
    headers: List[tuple] = field(default_factory=list)   # (time, title, Segment)

    @property
    def rows(self) -> List[LogRow]:
        return self.log.rows


class ProtocolSim:
    name = "base"
    proto = "TCP"          # header format

    def __init__(self, cfg: SimConfig, data: Optional[bytes] = None):
        self.cfg = cfg
        self.data = make_data(cfg.size, cfg.seed) if data is None else data
        self.chunks = segment_message(self.data, cfg.mss)
        self.sched = Scheduler()
        self.log = EventLogger(self.sched)
        self.packets: List[PacketTrace] = []
        self.notes: List[str] = []
        self.windows: List[WindowSample] = []
        self.headers: List[tuple] = []
        self.data_sent = self.data_bytes_sent = self.retransmissions = 0
        self.control_sent = self.buffer_drops = self.segments_delivered = 0
        self.app = ReceivingApp(self.sched, cfg.rcv_buffer, cfg.read_rate, cfg.mss, self.on_app_read)

        rng = random.Random(f"net-{cfg.seed}")
        self.sender_host = Demultiplexer(cfg.src_ip)
        self.receiver_host = Demultiplexer(cfg.dst_ip)
        self.open_sockets()
        self.forward = Channel(self.sched, self.log, rng, cfg, "data",
                               self.receiver_host.receive, self.packets)
        self.reverse = Channel(self.sched, self.log, rng, cfg, "ack",
                               self.sender_host.receive, self.packets)

    # ---- hooks for subclasses -------------------------------------------
    def start(self):
        raise NotImplementedError

    def on_data(self, seg: Segment):
        raise NotImplementedError

    def on_feedback(self, seg: Segment):
        pass

    def on_app_read(self):
        pass

    def finished(self) -> bool:
        """True when the sender knows (or assumes) that the transfer is over."""
        return True

    def window_text(self) -> str:
        return ""

    # ---- services used by subclasses ------------------------------------
    def open_sockets(self):
        c = self.cfg
        if self.proto == "UDP":
            self.receiver_host.bind_udp(c.dst_port, Socket("receiver", self.on_data))
            self.sender_host.bind_udp(c.src_port, Socket("sender", self.on_feedback))
        else:
            self.receiver_host.connect_tcp((c.src_ip, c.src_port, c.dst_ip, c.dst_port),
                                           Socket("receiver", self.on_data))
            self.sender_host.connect_tcp((c.dst_ip, c.dst_port, c.src_ip, c.src_port),
                                         Socket("sender", self.on_feedback))

    def send_data(self, seq: int, payload: bytes, retransmit=False, info="", **fields):
        c = self.cfg
        seg = Segment(c.src_port, c.dst_port, seq=seq, payload=payload, src_ip=c.src_ip,
                      dst_ip=c.dst_ip, proto=self.proto, **fields).seal()
        self.data_sent += 1
        self.data_bytes_sent += len(payload)
        self.retransmissions += retransmit
        self.log.add("SENDER", "RETRANSMIT" if retransmit else "SEND", seq, None,
                     self.window_text(), info or f"{len(payload)} bytes")
        self.forward.send(seg, retransmit)
        return seg

    def send_feedback(self, ack: int, flags: int, action="ACK", info="", window="", **fields):
        c = self.cfg
        seg = Segment(c.dst_port, c.src_port, ack=ack, flags=flags, src_ip=c.dst_ip,
                      dst_ip=c.src_ip, proto=self.proto, **fields).seal()
        self.control_sent += 1
        self.log.add("RECEIVER", action, None, ack, window, info)
        self.reverse.send(seg)
        return seg

    def deliver(self, payload: bytes, seq: int, reserved: int = 0) -> bool:
        """Pass in-order data up to the application if its buffer has room."""
        if not self.app.offer(payload, reserved):
            self.buffer_drops += 1
            self.log.add("RECEIVER", "DROP", seq, None, "", "receiver buffer full")
            return False
        self.segments_delivered += 1
        self.log.add("RECEIVER", "DELIVER", seq, None, "",
                     f"{len(payload)} bytes to process on port {self.cfg.dst_port}")
        return True

    # ---- run ------------------------------------------------------------
    def run(self) -> Result:
        self.start()
        self.sched.run()
        if self.sched.aborted:
            self.notes.append("Stopped by the event limit: the conditions are too bad to finish.")
        elif not self.finished():
            self.notes.append(f"STALLED: {self.name} waits forever because it has no timer "
                              "to recover from a lost packet or ACK.")
        received = bytes(self.app.received)
        return Result(self.cfg, self._metrics(received), self.log, self.packets, self.data,
                      received, self.notes, self.windows, self.headers)

    def _metrics(self, received: bytes) -> Metrics:
        f, size = self.forward, len(self.data)
        useful = min(len(received), size)
        t = self.app.last_read_time
        return Metrics(
            protocol=self.name, message_bytes=size, message_segments=len(self.chunks),
            segments_sent=self.data_sent,
            segments_delivered=min(self.segments_delivered, len(self.chunks)),
            retransmissions=self.retransmissions, control_sent=self.control_sent,
            lost=f.lost_data, overflow=f.overflow_data, corrupted=f.corrupt_data,
            buffer_drops=self.buffer_drops,
            loss_rate=(f.lost_data + f.overflow_data) / self.data_sent if self.data_sent else 0.0,
            completion_ms=t, throughput_kbps=useful * 8 / t if t else 0.0,
            efficiency=useful / self.data_bytes_sent if self.data_bytes_sent else 0.0,
            delivery_ratio=useful / size, intact=received == self.data)

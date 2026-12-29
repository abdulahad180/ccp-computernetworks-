"""Simplified TCP: handshake, byte numbering, flow control, congestion control, teardown.

Loss recovery follows TCP Reno (fast retransmit and fast recovery) with the
NewReno partial-ACK rule, so several losses in one window are repaired in turn.
"""
import random
from typing import Dict

from .base import ProtocolSim, Result, WindowSample
from .events import Timer
from .mux import Socket
from .segment import ACK, FIN, SYN, Segment

MAX_CONTROL_TRIES = 15


class TCPSim(ProtocolSim):
    name = "TCP"

    def __init__(self, cfg, data=None):
        super().__init__(cfg, data)
        rng = random.Random(f"isn-{cfg.seed}")
        mss = cfg.mss
        # --- client (sender) state ---
        self.c_state = "CLOSED"
        self.isn = rng.randrange(1000, 10000)
        self.first = self.isn + 1                    # sequence number of data byte 0
        self.end = self.first + len(self.data)       # sequence number of our FIN
        self.una = self.nxt = self.max_sent = self.first
        self.rwnd = 0
        self.cwnd = float(mss)
        self.ssthresh = float(cfg.ssthresh * mss)
        self.dup_acks = 0
        self.recovering = False
        self.recover = self.isn                      # highest byte sent when loss was seen
        self.timeout_una = -1                        # first missing byte at the last timeout
        self.stalled = False
        self.srtt = self.rttvar = None
        self.timed = None                            # (end seq, send time) of the timed segment
        self.rto = cfg.timeout or 3 * cfg.rtt
        # A floor above the queueing delay avoids needless timeouts (RFC 6298 uses 1 s).
        self.min_rto = 3 * cfg.rtt
        self.max_rto = max(60 * cfg.rtt, self.rto)
        self.rtx_timer = Timer(self.sched, self.on_timeout)
        self.persist_timer = Timer(self.sched, self.send_probe)
        self.persist_wait = self.rto
        self.c_timer = Timer(self.sched, self.client_control_timeout)
        self.c_tries = 0
        # --- server (receiver) state ---
        self.s_state = "LISTEN"
        self.s_isn = rng.randrange(1000, 10000)
        self.s_nxt = self.s_isn + 1
        self.rcv_nxt = 0
        self.ooo: Dict[int, bytes] = {}              # out-of-order segments by seq
        self.advertised = 0
        self.s_timer = Timer(self.sched, self.server_control_timeout)
        self.s_tries = 0
        self.gave_up = ""

    # ===== common =========================================================
    def open_sockets(self):
        c = self.cfg
        self.receiver_host.listen_tcp(c.dst_port, lambda syn: Socket("connection", self.on_data))
        self.sender_host.connect_tcp((c.dst_ip, c.dst_port, c.src_ip, c.src_port),
                                     Socket("sender", self.on_feedback))

    def finished(self):
        return True

    def run(self) -> Result:
        result = super().run()
        if self.gave_up:
            result.notes.append(self.gave_up)
        return result

    def window_text(self):
        """Windows in MSS. SS = slow start, CA = congestion avoidance, FR = fast recovery."""
        m = self.cfg.mss
        phase = "FR" if self.recovering else "SS" if self.cwnd < self.ssthresh else "CA"
        return (f"cwnd={self.cwnd / m:.1f} ssth={self.ssthresh / m:.1f} "
                f"rwnd={self.rwnd / m:.1f} {phase}")

    def sample(self, event=""):
        self.windows.append(WindowSample(self.sched.now, self.cwnd, self.ssthresh, self.rwnd,
                                         self.nxt - self.una, event))

    def state(self, node, text):
        self.log.add(node, "STATE", None, None, "", text)

    def keep_header(self, title, seg):
        if title not in [t for _, t, _ in self.headers]:
            self.headers.append((self.sched.now, title, seg))

    def client_control(self, title, seq, flags, retransmit=False):
        """SYN, pure ACK, FIN and probes: segments without data from the client."""
        c = self.cfg
        seg = Segment(c.src_port, c.dst_port, seq=seq, ack=self.s_nxt if flags & ACK else 0,
                      flags=flags, rwnd=65535, src_ip=c.src_ip, dst_ip=c.dst_ip).seal()
        self.control_sent += 1
        self.log.add("SENDER", "RETRANSMIT" if retransmit else "SEND", seq, seg.ack, self.c_state, title)
        self.keep_header(title, seg)
        self.forward.send(seg, retransmit)

    # ===== client: connection setup =======================================
    def start(self):
        self.c_state = "SYN_SENT"
        self.client_control("SYN", self.isn, SYN)
        self.c_timer.start(self.rto)

    def client_control_timeout(self):
        self.c_tries += 1
        if self.c_state == "TIME_WAIT":
            self.c_state = "CLOSED"
            self.state("SENDER", "TIME_WAIT over -> CLOSED")
            return
        if self.c_tries > MAX_CONTROL_TRIES:
            self.gave_up = f"Client gave up in state {self.c_state} after {MAX_CONTROL_TRIES} tries."
            return
        self.log.add("SENDER", "TIMEOUT", None, None, self.c_state, "no answer to SYN/FIN")
        if self.c_state == "SYN_SENT":
            self.client_control("SYN", self.isn, SYN, True)
        else:
            self.client_control("FIN+ACK", self.end, FIN | ACK, True)
        self.c_timer.start(self.rto)

    # ===== client: every arriving segment =================================
    def on_feedback(self, seg):
        if not seg.is_valid():
            self.log.add("SENDER", "DROP", None, seg.ack, "", "checksum error, segment ignored")
            return
        if seg.has(SYN):
            self.on_syn_ack(seg)
        elif seg.has(FIN):
            self.on_server_fin(seg)
        elif self.c_state == "ESTABLISHED":
            self.on_ack(seg)
        elif self.c_state == "FIN_WAIT_1" and seg.ack == self.end + 1:
            self.c_state = "FIN_WAIT_2"
            self.c_timer.stop()
            self.log.add("SENDER", "RECV", None, seg.ack, self.c_state, "our FIN is acknowledged")

    def on_syn_ack(self, seg):
        if seg.ack != self.isn + 1:
            return
        if self.c_state == "SYN_SENT":
            self.c_state = "ESTABLISHED"
            self.c_timer.stop()
            self.rwnd = seg.rwnd
            if self.c_tries == 0:
                self.measure_rtt(self.sched.now)
            self.c_tries = 0
            self.log.add("SENDER", "RECV", seg.seq, seg.ack, self.c_state, "SYN+ACK, connection established")
            self.client_control("ACK (handshake)", self.first, ACK)
            self.sample()
            self.try_send()
        else:
            self.client_control("ACK (handshake)", self.nxt, ACK, True)

    # ===== client: sending data ===========================================
    def try_send(self):
        """Send while in-flight data stays within min(cwnd, rwnd)."""
        c = self.cfg
        while self.nxt < self.end:
            n = min(c.mss, self.end - self.nxt)
            needed = self.nxt + n - self.una
            if needed > self.rwnd:
                if self.nxt == self.una and not self.persist_timer.running:
                    self.stalled = True
                    self.log.add("SENDER", "STATE", self.nxt, None, self.window_text(),
                                 "STALL: rwnd closed, persist timer on")
                    self.sample("stall")
                    self.persist_timer.start(self.persist_wait)
                break
            if needed > self.cwnd + 1e-6:
                break
            self.transmit(self.nxt, n)
            self.nxt += n
            self.max_sent = max(self.max_sent, self.nxt)
        self.sample()

    def transmit(self, seq, n):
        again = seq < self.max_sent
        offset = seq - self.first
        seg = self.send_data(seq, self.data[offset:offset + n], again,
                             f"bytes {offset}..{offset + n - 1}", ack=self.s_nxt, flags=ACK, rwnd=65535)
        self.keep_header("First data segment", seg)
        if again:
            self.timed = None                       # Karn: never time a retransmission
        elif self.timed is None:
            self.timed = (seq + n, self.sched.now)
        if not self.rtx_timer.running:
            self.rtx_timer.start(self.rto)

    def send_probe(self):
        """Zero-window probe: an old sequence number forces a fresh ACK."""
        if self.c_state != "ESTABLISHED" or not self.stalled:
            return
        self.client_control("Zero-window probe", self.una - 1, ACK)
        self.persist_wait = min(self.persist_wait * 2, self.max_rto)
        self.persist_timer.start(self.persist_wait)

    # ===== client: ACK processing =========================================
    def on_ack(self, seg):
        mss, old_rwnd = self.cfg.mss, self.rwnd
        if seg.ack < self.una or seg.ack > self.max_sent:
            return                                  # stale
        self.rwnd = seg.rwnd
        note = "ACK"
        if seg.ack > self.una:
            note = self.on_new_ack(seg.ack)
        elif seg.rwnd != old_rwnd:
            note = "window update"
        elif self.nxt > self.una:
            note = self.on_duplicate_ack()
        self.log.add("SENDER", "RECV", None, seg.ack, self.window_text(), note)
        self.keep_header("First data ACK", seg)
        if self.stalled and self.rwnd >= min(mss, self.end - self.una):
            self.stalled = False
            self.persist_timer.stop()
            self.persist_wait = self.rto
            self.log.add("SENDER", "STATE", None, None, self.window_text(), "RESUME: receive window opened")
            self.sample("resume")
        if self.una == self.end:
            self.close()
        else:
            self.try_send()

    def on_new_ack(self, ack):
        mss, acked = self.cfg.mss, ack - self.una
        self.una = ack
        self.nxt = max(self.nxt, ack)
        self.dup_acks = 0
        if self.timed and ack >= self.timed[0]:
            self.measure_rtt(self.sched.now - self.timed[1])
            self.timed = None
        if self.recovering:
            if ack > self.recover:
                self.recovering = False
                self.cwnd = self.ssthresh
                note = "full ACK, fast recovery ends"
            else:
                self.transmit(self.una, min(mss, self.end - self.una))
                self.cwnd = max(mss, self.cwnd - acked + mss)
                note = "partial ACK, resend next missing segment"
        elif self.cwnd < self.ssthresh:
            self.cwnd += min(acked, mss)            # slow start: doubles every RTT
            note = "new ACK, cwnd +1 MSS"
        else:
            self.cwnd += mss * mss / self.cwnd      # congestion avoidance: +1 MSS per RTT
            note = "new ACK, cwnd +1/cwnd"
        if self.una == self.nxt:
            self.rtx_timer.stop()
        else:
            self.rtx_timer.start(self.rto)
        return note

    def on_duplicate_ack(self):
        mss = self.cfg.mss
        self.dup_acks += 1
        if self.recovering:
            self.cwnd += mss                        # another segment has left the network
        elif self.dup_acks == 3 and self.una > self.recover:
            self.ssthresh = max((self.nxt - self.una) / 2, 2 * mss)
            self.recover = self.max_sent - 1
            self.recovering = True
            self.cwnd = self.ssthresh + 3 * mss
            self.transmit(self.una, min(mss, self.end - self.una))
            self.rtx_timer.start(self.rto)
            self.sample("fast retransmit")
            return "3 duplicate ACKs -> FAST RETRANSMIT"
        return f"duplicate ACK #{self.dup_acks}"

    def on_timeout(self):
        mss = self.cfg.mss
        if not self.recovering and self.una != self.timeout_una:
            # A second loss event for the same data keeps ssthresh (RFC 5681).
            self.ssthresh = max((self.nxt - self.una) / 2, 2 * mss)
        self.timeout_una = self.una
        self.cwnd = float(mss)
        self.recovering = False
        self.recover = self.max_sent - 1
        self.dup_acks = 0
        self.timed = None
        self.rto = min(self.rto * 2, self.max_rto)  # exponential back-off
        self.nxt = self.una                         # restart from the first missing byte
        self.log.add("SENDER", "TIMEOUT", self.una, None, self.window_text(),
                     f"cwnd back to 1 MSS, next RTO {self.rto:.0f} ms")
        self.sample("timeout")
        self.try_send()

    def measure_rtt(self, r):
        """Jacobson/Karels estimator (RFC 6298)."""
        if self.srtt is None:
            self.srtt, self.rttvar = r, r / 2
        else:
            self.rttvar = 0.75 * self.rttvar + 0.25 * abs(self.srtt - r)
            self.srtt = 0.875 * self.srtt + 0.125 * r
        self.rto = min(max(self.srtt + 4 * self.rttvar, self.min_rto), self.max_rto)

    # ===== client: teardown ===============================================
    def close(self):
        self.rtx_timer.stop()
        self.persist_timer.stop()
        self.c_state, self.c_tries = "FIN_WAIT_1", 0
        self.client_control("FIN+ACK", self.end, FIN | ACK)
        self.c_timer.start(self.rto)

    def on_server_fin(self, seg):
        self.log.add("SENDER", "RECV", seg.seq, seg.ack, self.c_state, "FIN from server")
        self.c_state = "TIME_WAIT"
        self.s_nxt = seg.seq + 1
        self.client_control("ACK (of server FIN)", self.end + 1, ACK)
        self.c_timer.start(4 * self.rto)            # stands in for 2 x MSL

    # ===== server =========================================================
    def free_window(self):
        """Advertised window. Hidden while under one MSS (silly window avoidance)."""
        free = self.app.free
        return free if free >= self.cfg.mss else 0

    def server_send(self, flags, info, action="ACK"):
        self.advertised = self.free_window()
        seg = self.send_feedback(self.rcv_nxt, flags, action, info,
                                 f"rwnd={self.advertised} bytes", rwnd=self.advertised,
                                 seq=self.s_isn if flags & SYN else self.s_isn + 1)
        if flags & (SYN | FIN):
            self.keep_header("SYN+ACK" if flags & SYN else "Server FIN+ACK", seg)

    def server_control_timeout(self):
        self.s_tries += 1
        if self.s_tries > MAX_CONTROL_TRIES:
            self.s_state = "CLOSED"
            return
        self.log.add("RECEIVER", "TIMEOUT", None, None, self.s_state, "no answer to SYN+ACK/FIN")
        if self.s_state == "SYN_RCVD":
            self.server_send(SYN | ACK, "SYN+ACK again", "RETRANSMIT")
        elif self.s_state == "LAST_ACK":
            self.server_send(FIN | ACK, "FIN+ACK again", "RETRANSMIT")
        self.s_timer.start(3 * self.cfg.rtt * min(2 ** self.s_tries, 16))

    def on_data(self, seg):
        """Every segment that reaches the server's connection socket."""
        if not seg.is_valid():
            self.log.add("RECEIVER", "DROP", seg.seq, None, "", "checksum error, segment ignored")
            return
        if seg.has(SYN):
            if self.s_state == "LISTEN":
                self.s_state = "SYN_RCVD"
                self.rcv_nxt = seg.seq + 1
                self.log.add("RECEIVER", "RECV", seg.seq, None, self.s_state, "SYN")
            if self.s_state == "SYN_RCVD":
                self.server_send(SYN | ACK, "SYN+ACK", "SEND")
                self.s_timer.start(3 * self.cfg.rtt)
            return
        if self.s_state == "LISTEN":
            return
        if self.s_state == "SYN_RCVD":
            self.s_state = "ESTABLISHED"
            self.s_timer.stop()
            self.s_tries = 0
            self.log.add("RECEIVER", "RECV", seg.seq, seg.ack, self.s_state, "handshake complete")
        if seg.has(FIN):
            self.on_client_fin(seg)
        elif seg.length:
            self.on_client_data(seg)
        elif self.s_state == "LAST_ACK" and seg.ack == self.s_isn + 2:
            self.s_state = "CLOSED"
            self.s_timer.stop()
            self.log.add("RECEIVER", "RECV", seg.seq, seg.ack, "CLOSED", "last ACK, connection closed")
        elif seg.seq < self.rcv_nxt:
            self.server_send(ACK, "answer to window probe")

    def on_client_data(self, seg):
        info = "cumulative ACK"
        if seg.seq == self.rcv_nxt:
            held = sum(map(len, self.ooo.values()))
            if self.deliver(seg.payload, seg.seq, reserved=held):
                self.rcv_nxt += seg.length
                while self.rcv_nxt in self.ooo:
                    data = self.ooo.pop(self.rcv_nxt)
                    self.deliver(data, self.rcv_nxt)
                    self.rcv_nxt += len(data)
        elif seg.seq > self.rcv_nxt:
            info = f"duplicate ACK, still waiting for {self.rcv_nxt}"
            if seg.seq in self.ooo:
                self.log.add("RECEIVER", "DROP", seg.seq, None, "", "duplicate of buffered segment")
            elif seg.seq + seg.length - self.rcv_nxt <= self.app.free:
                self.ooo[seg.seq] = seg.payload
                self.log.add("RECEIVER", "BUFFER", seg.seq, None, "", f"gap before it, need {self.rcv_nxt}")
            else:
                self.buffer_drops += 1
                self.log.add("RECEIVER", "DROP", seg.seq, None, "", "outside the receive window")
        else:
            self.log.add("RECEIVER", "DROP", seg.seq, None, "", "duplicate of delivered segment")
        self.server_send(ACK, info)

    def on_app_read(self):
        if self.s_state == "ESTABLISHED" and self.advertised == 0 and self.free_window():
            self.server_send(ACK, "window update (app read)")
        self.maybe_server_fin()

    def on_client_fin(self, seg):
        if self.s_state == "ESTABLISHED" and seg.seq == self.rcv_nxt:
            self.rcv_nxt += 1
            self.s_state = "CLOSE_WAIT"
            self.log.add("RECEIVER", "RECV", seg.seq, None, self.s_state, "FIN from client")
        self.server_send(ACK, "ACK of client FIN")
        self.maybe_server_fin()

    def maybe_server_fin(self):
        """The server closes once its application has read everything."""
        if self.s_state == "CLOSE_WAIT" and not self.app.buffer:
            self.s_state, self.s_tries = "LAST_ACK", 0
            self.server_send(FIN | ACK, "server has no more data", "SEND")
            self.s_timer.start(3 * self.cfg.rtt)

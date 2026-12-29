"""UDP: connectionless, best effort. No handshake, no ACKs, no retransmission."""
from .base import ProtocolSim


class UDPSim(ProtocolSim):
    name = "UDP"
    proto = "UDP"

    def start(self):
        # The application hands over everything at once; the link rate paces it.
        for i, chunk in enumerate(self.chunks):
            self.send_data(i, chunk, info=f"{len(chunk)} bytes, no connection, no ACK expected")

    def on_data(self, seg):
        if not seg.is_valid():
            self.log.add("RECEIVER", "DROP", seg.seq, None, "", "checksum error, datagram discarded")
            return
        self.log.add("RECEIVER", "RECV", seg.seq, None, "", "checksum ok")
        self.deliver(seg.payload, seg.seq)

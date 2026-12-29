"""Transport segment, segmentation of a message, and in-order reassembly."""
import copy
import ipaddress
from dataclasses import dataclass
from typing import Iterable, List

from . import checksum as cs

# Flag bits. FIN/SYN/ACK match real TCP. NAK is a teaching-only bit for RDT 2.0/2.1.
FIN, SYN, ACK, NAK = 0x01, 0x02, 0x10, 0x80
FLAG_NAMES = ((SYN, "SYN"), (FIN, "FIN"), (ACK, "ACK"), (NAK, "NAK"))


@dataclass
class Segment:
    src_port: int = 0
    dst_port: int = 0
    seq: int = 0
    ack: int = 0
    flags: int = 0
    rwnd: int = 0
    checksum: int = 0
    payload: bytes = b""
    src_ip: str = "10.0.0.1"
    dst_ip: str = "10.0.0.2"
    proto: str = "TCP"          # "UDP" uses the 8-byte header

    @property
    def length(self) -> int:
        """Payload length in bytes."""
        return len(self.payload)

    @property
    def header_size(self) -> int:
        return 8 if self.proto == "UDP" else 20

    @property
    def flag_text(self) -> str:
        return "+".join(n for bit, n in FLAG_NAMES if self.flags & bit) or "-"

    def has(self, flag: int) -> bool:
        return bool(self.flags & flag)

    def to_bytes(self) -> bytes:
        """Everything the checksum covers: pseudo-header, header, payload.

        A UDP header has no sequence number, so UDP's seq (kept only to label
        the trace) is deliberately left out.
        """
        proto_no = 17 if self.proto == "UDP" else 6
        pseudo = (ipaddress.ip_address(self.src_ip).packed
                  + ipaddress.ip_address(self.dst_ip).packed
                  + bytes([0, proto_no])
                  + (self.header_size + self.length).to_bytes(2, "big"))
        head = self.src_port.to_bytes(2, "big") + self.dst_port.to_bytes(2, "big")
        if self.proto == "UDP":
            head += (self.header_size + self.length).to_bytes(2, "big")
        else:
            head += (self.seq.to_bytes(4, "big") + self.ack.to_bytes(4, "big")
                     + bytes([0x50, self.flags]) + self.rwnd.to_bytes(2, "big"))
        return pseudo + head + self.payload

    def seal(self) -> "Segment":
        """Fill in the checksum field (done by the sender)."""
        self.checksum = cs.compute(self.to_bytes())
        return self

    def is_valid(self) -> bool:
        """Verify the checksum (done by the receiver)."""
        return cs.verify(self.to_bytes(), self.checksum)

    def copy(self) -> "Segment":
        return copy.copy(self)

    def describe(self) -> str:
        return (f"src_port={self.src_port} dst_port={self.dst_port} seq={self.seq} "
                f"ack={self.ack} flags={self.flag_text} rwnd={self.rwnd} "
                f"checksum=0x{self.checksum:04X} len={self.length}")


def segment_message(data: bytes, mss: int) -> List[bytes]:
    """Split application data into chunks of at most mss bytes."""
    if mss < 1:
        raise ValueError("MSS must be at least 1")
    return [data[i:i + mss] for i in range(0, len(data), mss)]


def reassemble(segments: Iterable[Segment]) -> bytes:
    """Rebuild the message from byte-numbered segments in any order.

    Duplicates are ignored; a gap raises ValueError.
    """
    out = bytearray()
    ordered = sorted(segments, key=lambda s: s.seq)
    base = ordered[0].seq if ordered else 0
    for s in ordered:
        offset = s.seq - base
        if offset > len(out):
            raise ValueError(f"missing bytes {base + len(out)}..{s.seq - 1}")
        if offset + s.length > len(out):
            out += s.payload[len(out) - offset:]
    return bytes(out)

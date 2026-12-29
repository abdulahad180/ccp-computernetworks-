"""16-bit one's-complement Internet checksum (RFC 1071), as used by UDP and TCP."""


def ones_complement_sum(data: bytes) -> int:
    if len(data) % 2:
        data += b"\x00"                       # pad to a whole 16-bit word
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) | data[i + 1]
        total = (total & 0xFFFF) + (total >> 16)   # wrap the carry around
    return total


def compute(data: bytes) -> int:
    """Checksum = one's complement of the one's-complement sum."""
    return ~ones_complement_sum(data) & 0xFFFF


def verify(data: bytes, checksum: int) -> bool:
    """The sum of all words plus the checksum must be 0xFFFF (all ones)."""
    total = ones_complement_sum(data) + checksum
    total = (total & 0xFFFF) + (total >> 16)
    return total == 0xFFFF


def demo() -> str:
    """Three cases: clean, one flipped bit, and two offsetting errors."""
    from .segment import Segment
    out = []

    def show(title, seg, expect):
        words = seg.to_bytes()
        total = ones_complement_sum(words)
        ok = seg.is_valid()
        out.append(f"\n{title}")
        out.append(f"  payload            : {seg.payload!r}")
        out.append(f"  sum of 16-bit words: 0x{total:04X}   checksum field: 0x{seg.checksum:04X}")
        out.append(f"  sum + checksum     : 0x{ones_complement_sum(words + seg.checksum.to_bytes(2, 'big')):04X}"
                   f"   (0xFFFF means no error seen)")
        out.append(f"  receiver verdict   : {'ACCEPT' if ok else 'DROP'}  -> {expect}")

    seg = Segment(src_port=5000, dst_port=53, payload=b"HELLO UDP!", proto="UDP").seal()
    out.append("UDP CHECKSUM DEMONSTRATION")
    out.append(f"UDP header: src_port={seg.src_port} dst_port={seg.dst_port} "
               f"length={8 + seg.length} checksum=0x{seg.checksum:04X}")
    show("Case 1: segment arrives clean", seg, "correct")

    flipped = seg.copy()
    flipped.payload = bytes([seg.payload[0] ^ 0x01]) + seg.payload[1:]
    show("Case 2: one bit flipped in transit", flipped, "error detected")

    # Add 1 to one 16-bit word and subtract 1 from another: the sum is unchanged.
    p = bytearray(seg.payload)
    p[1] += 1
    p[3] -= 1
    offset = seg.copy()
    offset.payload = bytes(p)
    show("Case 3: two offsetting errors (word 1 is +1, word 2 is -1)", offset,
         "error NOT detected (limitation of the checksum)")
    return "\n".join(out)

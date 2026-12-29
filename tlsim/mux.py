"""Multiplexing and demultiplexing: which socket gets an arriving segment?

UDP: the socket is found from the destination port only.
TCP: the socket is found from (source IP, source port, destination IP, destination port).
"""
from typing import Callable, Dict, List, Optional, Tuple

from .segment import ACK, SYN, Segment

FourTuple = Tuple[str, int, str, int]


class Socket:
    def __init__(self, name: str, handler: Optional[Callable[[Segment], None]] = None):
        self.name, self.handler = name, handler
        self.inbox: List[Segment] = []


class Demultiplexer:
    """The socket tables of one host."""

    def __init__(self, ip: str):
        self.ip = ip
        self.udp: Dict[int, Socket] = {}
        self.listeners: Dict[int, Callable[[Segment], Socket]] = {}
        self.tcp: Dict[FourTuple, Socket] = {}

    def bind_udp(self, port: int, sock: Socket) -> Socket:
        if port in self.udp:
            raise ValueError(f"UDP port {port} is already in use")
        self.udp[port] = sock
        return sock

    def listen_tcp(self, port: int, accept: Callable[[Segment], Socket]):
        """A welcoming socket: accept() makes one new socket per connection."""
        self.listeners[port] = accept

    def connect_tcp(self, key: FourTuple, sock: Socket) -> Socket:
        self.tcp[key] = sock
        return sock

    def lookup(self, seg: Segment) -> Optional[Socket]:
        if seg.dst_ip != self.ip:
            return None
        if seg.proto == "UDP":
            return self.udp.get(seg.dst_port)
        key = (seg.src_ip, seg.src_port, seg.dst_ip, seg.dst_port)
        if key not in self.tcp and seg.has(SYN) and seg.dst_port in self.listeners:
            self.tcp[key] = self.listeners[seg.dst_port](seg)
        return self.tcp.get(key)

    def receive(self, seg: Segment) -> Optional[Socket]:
        """Deliver a segment to its socket. None means no socket matched."""
        sock = self.lookup(seg)
        if sock:
            sock.inbox.append(seg)
            if sock.handler:
                sock.handler(seg)
        return sock


SERVER_IP = "10.0.0.100"
CLIENTS = [("10.0.0.1", 9157, "client A"), ("10.0.0.2", 9157, "client B"),
           ("10.0.0.2", 5775, "client B, second process")]


def run_demo(server_port: int = 80):
    """Several client processes talk to one server port, by UDP and by TCP.

    Returns (udp_deliveries, tcp_deliveries, server); each delivery is
    (client name, segment, socket).
    """
    server = Demultiplexer(SERVER_IP)
    server.bind_udp(server_port, Socket(f"UDP socket #1 (port {server_port})"))

    def accept(_syn):
        return Socket(f"TCP connection socket #{len(server.tcp) + 1}")
    server.listen_tcp(server_port, accept)

    udp, tcp = [], []
    for ip, port, name in CLIENTS:
        seg = Segment(port, server_port, payload=f"hello from {name}".encode(),
                      src_ip=ip, dst_ip=SERVER_IP, proto="UDP").seal()
        udp.append((name, seg, server.receive(seg)))
    for ip, port, name in CLIENTS:
        server.receive(Segment(port, server_port, flags=SYN, src_ip=ip, dst_ip=SERVER_IP).seal())
        seg = Segment(port, server_port, seq=1, ack=1, flags=ACK,
                      payload=f"GET / from {name}".encode(), src_ip=ip, dst_ip=SERVER_IP).seal()
        tcp.append((name, seg, server.receive(seg)))
    return udp, tcp, server


def demo_text(server_port: int = 80) -> str:
    udp, tcp, server = run_demo(server_port)
    out = ["MULTIPLEXING / DEMULTIPLEXING DEMONSTRATION",
           f"Server {SERVER_IP}, all clients send to destination port {server_port}"]

    def table(title, rows):
        out.append(f"\n{title}")
        out.append(f"  {'client process':<26}{'source':<18}{'destination':<18}delivered to")
        for name, seg, sock in rows:
            out.append(f"  {name:<26}{seg.src_ip + ':' + str(seg.src_port):<18}"
                       f"{seg.dst_ip + ':' + str(seg.dst_port):<18}{sock.name if sock else 'NO SOCKET'}")
        out.append(f"  => {len({id(s) for _, _, s in rows})} socket(s) used for {len(rows)} clients")

    table("UDP: demultiplexed by destination port only", udp)
    table("TCP: demultiplexed by the 4-tuple (src IP, src port, dst IP, dst port)", tcp)
    out.append("\nMessages waiting in the single UDP socket:")
    for seg in server.udp[server_port].inbox:
        out.append(f"  from {seg.src_ip}:{seg.src_port}  {seg.payload.decode()!r}")
    out.append("Reply path: the server swaps source and destination, for example "
               f"{SERVER_IP}:{server_port} -> {CLIENTS[0][0]}:{CLIENTS[0][1]}")
    stray = Segment(4000, 9999, payload=b"?", src_ip="10.0.0.1", dst_ip=SERVER_IP, proto="UDP")
    out.append(f"Segment to unused port 9999: {'delivered' if server.receive(stray) else 'dropped, no matching socket'}")
    return "\n".join(out)

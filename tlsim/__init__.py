"""Transport layer protocol simulator. Standard library only, no real network traffic."""
from .base import ProtocolSim, Result
from .config import ConfigError, SimConfig
from .gbn import GBNSim
from .rdt import RDT10, RDT20, RDT21, RDT22, RDT30
from .sr import SRSim
from .tcp import TCPSim
from .udp import UDPSim

PROTOCOLS = {
    "udp": UDPSim, "rdt1.0": RDT10, "rdt2.0": RDT20, "rdt2.1": RDT21, "rdt2.2": RDT22,
    "rdt3.0": RDT30, "gbn": GBNSim, "sr": SRSim, "tcp": TCPSim,
}


def simulate(protocol: str, cfg: SimConfig, data: bytes = None) -> Result:
    """Run one transfer and return its log, packet traces and metrics."""
    if data is not None:
        cfg.size = len(data)
        cfg.validate()
    return PROTOCOLS[protocol](cfg, data).run()

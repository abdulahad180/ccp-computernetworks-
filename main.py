"""Command-line front end of the transport layer simulator."""
import argparse
import sys
from pathlib import Path

from tlsim import PROTOCOLS, ConfigError, SimConfig, simulate
from tlsim import checksum, mux

OUT = Path(__file__).resolve().parent / "outputs"
RELIABLE = ("rdt3.0", "gbn", "sr", "tcp")


def build_parser():
    p = argparse.ArgumentParser(
        description="Transport Layer Protocol Simulator and Network Communication Analyzer",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument("--protocol", choices=list(PROTOCOLS), default="gbn", help="protocol to simulate")
    p.add_argument("--demo", choices=["checksum", "mux", "compare"],
                   help="run a demonstration instead of one transfer")
    g = p.add_argument_group("application data")
    g.add_argument("--size", type=int, default=20000, help="message size in bytes")
    g.add_argument("--message", help="send this text instead of generated data")
    g.add_argument("--file", help="send the contents of this local file (still simulated)")
    g.add_argument("--mss", type=int, default=1000, help="maximum segment size in bytes")
    g.add_argument("--src-port", type=int, default=5000, help="source port")
    g.add_argument("--dst-port", type=int, default=80, help="destination port")
    g = p.add_argument_group("network conditions (probabilities 0..1, times in simulated ms)")
    g.add_argument("--loss", type=float, default=0.0, help="data segment loss probability")
    g.add_argument("--corrupt", type=float, default=0.0, help="bit-error probability per segment")
    g.add_argument("--ack-loss", type=float, default=0.0, help="ACK loss probability")
    g.add_argument("--ack-corrupt", type=float, default=None,
                   help="ACK corruption probability (None = same as --corrupt)")
    g.add_argument("--delay", type=float, default=50.0, help="one-way propagation delay")
    g.add_argument("--jitter", type=float, default=0.0, help="maximum random extra delay")
    g.add_argument("--reorder", type=float, default=0.0, help="probability that a segment is overtaken")
    g.add_argument("--bandwidth", type=float, default=1.0, help="sender link rate in Mbit/s")
    g.add_argument("--capacity", type=int, default=0,
                   help="bottleneck capacity in segments per RTT (0 = unlimited)")
    g.add_argument("--queue", type=int, default=None, help="bottleneck queue slots (None = automatic)")
    g = p.add_argument_group("protocol and receiver")
    g.add_argument("--window", type=int, default=4, help="window N for Go-Back-N and Selective Repeat")
    g.add_argument("--seq-space", type=int, default=None, help="sequence space (None = automatic)")
    g.add_argument("--timeout", type=float, default=None, help="retransmission timeout (None = automatic)")
    g.add_argument("--ssthresh", type=int, default=8, help="initial TCP ssthresh in segments")
    g.add_argument("--rcv-buffer", type=int, default=65535, help="receiver buffer in bytes")
    g.add_argument("--read-rate", type=float, default=0.0,
                   help="application read speed in bytes/ms (0 = instant)")
    g = p.add_argument_group("run and output")
    g.add_argument("--seed", type=int, default=1, help="random seed; same seed = same run")
    g.add_argument("--rows", type=int, default=60, help="timeline rows to print (0 = all)")
    g.add_argument("--no-headers", action="store_true", help="hide the TCP header listing")
    return p


CONFIG_KEYS = ("size mss src_port dst_port loss corrupt ack_loss ack_corrupt delay jitter reorder "
               "bandwidth capacity queue window seq_space timeout ssthresh rcv_buffer read_rate seed").split()


def make_config(args) -> SimConfig:
    return SimConfig(**{k: getattr(args, k) for k in CONFIG_KEYS})


def is_state_name(window: str) -> bool:
    """TCP connection states such as SYN_SENT are shown after the description."""
    return window.isupper()


def ladder(rows, limit=0) -> str:
    """Three-column text timeline: sender | network | receiver."""
    left, right = 54, 50
    out = [f"{'time ms':>9}  {'SENDER':<{left}} {'NETWORK':^9} RECEIVER", "-" * 125]
    shown = rows[:limit] if limit else rows
    for r in shown:
        text = r.action
        if r.seq is not None:
            text += f" seq={r.seq}"
        if r.ack is not None:
            text += f" ack={r.ack}"
        if r.node == "NETWORK":
            mark = "--X" if r.action == "DROP" else "~~!~~"
            out.append(f"{r.time:9.1f}  {'':<{left}} {mark:^9} {r.action}: {r.info}")
        elif r.node == "SENDER":
            arrow = "------->" if r.action in ("SEND", "RETRANSMIT") else ""
            extra = r.window or r.info
            if r.action in ("STATE", "TIMEOUT", "DROP") or (r.action == "RECV" and ("FAST" in r.info or not r.window)):
                extra = r.info
            elif is_state_name(r.window):
                extra = f"{r.info} ({r.window})"
            out.append(f"{r.time:9.1f}  {(text + ' ' + extra)[:left]:<{left}} {arrow}")
        else:
            arrow = "<-------" if r.action in ("ACK", "NAK", "SEND", "RETRANSMIT") else ""
            extra = f"[{r.window}] {r.info}" if r.window else r.info
            out.append(f"{r.time:9.1f}  {'':<{left}} {arrow:^9} {(text + ' ' + extra)[:right + 10]}")
    if len(shown) < len(rows):
        out.append(f"... {len(rows) - len(shown)} more rows are in the saved log (use --rows 0 to print all)")
    return "\n".join(out)


def header_listing(result) -> str:
    out = ["TCP SEGMENT HEADERS"]
    for t, title, seg in result.headers:
        out.append(f"  t={t:7.1f}  {title}")
        out.append(f"             {seg.describe()}")
    return "\n".join(out)


def describe_run(args, cfg, result) -> str:
    m = result.metrics
    lines = [f"=== {m.protocol}: {cfg.src_ip}:{cfg.src_port} -> {cfg.dst_ip}:{cfg.dst_port} ===",
             f"Segmentation: {m.message_bytes} bytes / MSS {cfg.mss} = {m.message_segments} segments",
             f"Channel: loss={cfg.loss:.0%} corrupt={cfg.corrupt:.0%} ack-loss={cfg.ack_loss:.0%} "
             f"ack-corrupt={cfg.ack_corrupt:.0%} delay={cfg.delay:g}ms jitter={cfg.jitter:g}ms "
             f"capacity={cfg.capacity or 'unlimited'} seed={cfg.seed}", ""]
    if result.headers and not args.no_headers:
        lines += [header_listing(result), ""]
    if args.protocol == "tcp":
        lines.append("Windows are in MSS. SS = slow start, CA = congestion avoidance, FR = fast recovery")
    lines += [ladder(result.rows, args.rows), "", "METRICS", m.report()]
    lines += [f"  NOTE: {n}" for n in dict.fromkeys(result.notes)]
    return "\n".join(lines)


def compare(args, data) -> str:
    out = ["PROTOCOL COMPARISON on identical settings",
           f"{'protocol':<18}{'sent':>6}{'retx':>6}{'time ms':>10}{'kbit/s':>9}{'effic.':>8}{'deliv.':>8}  intact"]
    for key in PROTOCOLS:
        m = simulate(key, make_config(args), data).metrics
        out.append(f"{m.protocol:<18}{m.segments_sent:>6}{m.retransmissions:>6}{m.completion_ms:>10.1f}"
                   f"{m.throughput_kbps:>9.1f}{m.efficiency:>8.1%}{m.delivery_ratio:>8.1%}  {'YES' if m.intact else 'NO'}")
    return "\n".join(out)


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.demo == "checksum":
        print(checksum.demo())
        return 0
    if args.demo == "mux":
        print(mux.demo_text(args.dst_port))
        return 0
    try:
        data = None
        if args.message:
            data = args.message.encode()
        elif args.file:
            data = Path(args.file).read_bytes()
        if args.demo == "compare":
            print(compare(args, data))
            return 0
        cfg = make_config(args)
        result = simulate(args.protocol, cfg, data)
    except (ConfigError, OSError) as e:
        parser.error(str(e))
    text = describe_run(args, cfg, result)
    if args.message:
        text += f"\n  Receiver process got: {result.received.decode(errors='replace')!r}"
    print(text)
    OUT.mkdir(exist_ok=True)
    stem = OUT / f"{args.protocol}_seed{cfg.seed}"
    result.log.save_csv(f"{stem}_log.csv")
    args.rows = 0
    Path(f"{stem}_run.txt").write_text(describe_run(args, cfg, result), encoding="utf-8")
    print(f"\nLog saved to outputs/{stem.name}_log.csv and outputs/{stem.name}_run.txt")
    # Only a protocol that promises reliability fails the run when data is wrong.
    return 1 if args.protocol in RELIABLE and not result.metrics.intact else 0


if __name__ == "__main__":
    sys.exit(main())

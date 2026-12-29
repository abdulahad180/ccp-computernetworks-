"""Compare RDT 3.0, GBN, SR, TCP and UDP in four scenarios and draw all graphs."""
import csv
from pathlib import Path
from statistics import mean

import plotting
from tlsim import SimConfig, simulate

OUT = Path(__file__).resolve().parent / "results"
PROTOCOLS = ["udp", "rdt3.0", "gbn", "sr", "tcp"]
SEEDS = [1, 2, 3, 4, 5]
COMMON = dict(size=40000, mss=1000, window=8)
SCENARIOS = {
    "A": ("ideal channel", dict()),
    "B": ("10% loss + 5% corruption", dict(loss=0.10, corrupt=0.05)),
    "C": ("20% ACK loss + high delay", dict(ack_loss=0.20, delay=200)),
    "D": ("small buffer + limited capacity", dict(rcv_buffer=4000, read_rate=25, capacity=5)),
}
AVERAGED = ["segments_sent", "segments_delivered", "retransmissions", "lost", "overflow", "corrupted",
            "buffer_drops", "loss_rate", "completion_ms", "throughput_kbps", "efficiency", "delivery_ratio"]


def run_all():
    raw, summary = [], []
    for key, (description, conditions) in SCENARIOS.items():
        for protocol in PROTOCOLS:
            runs = []
            for seed in SEEDS:
                m = simulate(protocol, SimConfig(seed=seed, **COMMON, **conditions)).metrics.as_dict()
                runs.append(m)
                raw.append({"scenario": key, "seed": seed, **m})
            row = {"scenario": key, "description": description, "protocol": runs[0]["protocol"]}
            row.update({k: round(mean(r[k] for r in runs), 4) for k in AVERAGED})
            row["intact_runs"] = f"{sum(r['intact'] for r in runs)}/{len(runs)}"
            summary.append(row)
    return raw, summary


def write_csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def table_text(summary) -> str:
    head = ("| Scenario | Protocol | Sent | Retx | Loss rate | Time (ms) | Throughput (kbit/s) "
            "| Efficiency | Delivery | Intact runs |")
    lines = [head, "|" + "---|" * 10]
    for r in summary:
        lines.append(f"| {r['scenario']} | {r['protocol']} | {r['segments_sent']:.1f} | {r['retransmissions']:.1f} "
                     f"| {r['loss_rate']:.1%} | {r['completion_ms']:.0f} | {r['throughput_kbps']:.1f} "
                     f"| {r['efficiency']:.1%} | {r['delivery_ratio']:.1%} | {r['intact_runs']} |")
    return "\n".join(lines)


def cwnd_run():
    """No random loss: every drop comes from exceeding the bottleneck capacity."""
    return simulate("tcp", SimConfig(size=150000, capacity=10, ssthresh=32, seed=1))


def rwnd_run():
    return simulate("tcp", SimConfig(size=20000, rcv_buffer=4000, read_rate=6, seed=1))


TIMELINE = dict(size=8000, window=4, loss=0.15, ack_loss=0.1, delay=40, seed=12)


def main():
    OUT.mkdir(exist_ok=True)
    raw, summary = run_all()
    write_csv(OUT / "results_raw.csv", raw)
    write_csv(OUT / "results.csv", summary)
    (OUT / "comparison_table.md").write_text(table_text(summary) + "\n", encoding="utf-8")
    print(table_text(summary))

    bars = [
        ("retransmissions", "Retransmitted segments (mean of 5 seeds)", "segments", lambda v: f"{v:.1f}"),
        ("completion_ms", "Completion time (mean of 5 seeds)", "simulated ms", lambda v: f"{v:,.0f}"),
        ("throughput_kbps", "Useful throughput (mean of 5 seeds)", "kbit/s", lambda v: f"{v:.0f}"),
        ("delivery_ratio", "Delivery ratio (mean of 5 seeds)", "share of message delivered", lambda v: f"{v:.1%}"),
    ]
    for metric, title, unit, fmt in bars:
        plotting.scenario_bars(summary, metric, title, unit, fmt, OUT / f"{metric}.png")
    plotting.cwnd_plot(cwnd_run(), OUT / "cwnd_vs_time.png")
    plotting.rwnd_plot(rwnd_run(), OUT / "rwnd_vs_time.png")
    for p, name in (("gbn", "Go-Back-N"), ("sr", "Selective Repeat")):
        plotting.packet_timeline(simulate(p, SimConfig(**TIMELINE)), OUT / f"timeline_{p}.png",
                                 f"{name}, window 4, 15% data loss, 10% ACK loss")
    print(f"\nSaved tables and graphs to {OUT.name}/")


if __name__ == "__main__":
    main()

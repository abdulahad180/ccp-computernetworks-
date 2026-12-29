"""Draw docs/architecture.png."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plotting import AQUA, BLUE, INK, MUTED, ORANGE, plt, save  # noqa: E402

fig, ax = plt.subplots(figsize=(13, 6.6))
ax.set_xlim(-1, 131)
ax.set_ylim(0, 66)
ax.axis("off")


def box(x, y, w, h, title, lines, color):
    ax.add_patch(plt.Rectangle((x, y), w, h, facecolor="white", edgecolor=color, lw=2))
    ax.add_patch(plt.Rectangle((x, y + h - 4.6), w, 4.6, facecolor=color, edgecolor=color, lw=2, alpha=0.16))
    ax.text(x + w / 2, y + h - 2.4, title, ha="center", va="center", fontweight="bold", fontsize=10.5)
    ax.text(x + 1.5, y + h - 6.5, "\n".join(lines), ha="left", va="top", fontsize=9, linespacing=1.55)


def arrow(p, q, text="", dx=0, dy=1.4, color=INK, ls="-"):
    ax.annotate("", xy=q, xytext=p, arrowprops=dict(arrowstyle="-|>", color=color, lw=1.7, ls=ls,
                                                 shrinkA=0, shrinkB=0))
    if text:
        ax.text((p[0] + q[0]) / 2 + dx, (p[1] + q[1]) / 2 + dy, text, ha="center", fontsize=8.8, color=MUTED)


ax.text(0, 63.5, "SENDER HOST 10.0.0.1", fontsize=9.5, color=MUTED, fontweight="bold")
ax.text(92, 63.5, "RECEIVER HOST 10.0.0.2", fontsize=9.5, color=MUTED, fontweight="bold")
box(0, 50, 38, 12, "Application sender", ["message or file, size, ports", "application.py"], BLUE)
box(0, 20, 38, 24, "Transport processing", ["segmentation by MSS (segment.py)", "ports, sequence numbers, checksum",
    "protocol logic: UDP, RDT, GBN, SR, TCP", "send window and timers", "cwnd, ssthresh, rwnd (tcp.py)"], BLUE)
box(49, 20, 32, 24, "Channel simulation", ["loss, corruption, ACK loss", "delay, jitter, reordering",
    "bottleneck capacity and queue", "channel.py"], ORANGE)
box(92, 20, 38, 24, "Receiver transport", ["demultiplexing to a socket (mux.py)", "checksum verification",
    "reordering and buffering", "ACK / NAK generation", "advertised window"], AQUA)
box(92, 50, 38, 12, "Application delivery", ["finite buffer, read rate", "application.py"], AQUA)
box(0, 1, 60, 12, "Scheduler and event logger", ["simulated clock, timers, every SEND, RECV, ACK, TIMEOUT ...",
                                                "events.py"], MUTED)
box(70, 1, 60, 12, "Metrics and presentation", ["metrics.py -> main.py (CLI), experiments.py (graphs),",
                                              "app.py (dashboard)"], MUTED)
arrow((19, 50), (19, 44), "bytes", dx=5, dy=-0.6)
arrow((38, 36), (49, 36), "segments")
arrow((81, 36), (92, 36), "segments")
arrow((92, 27), (81, 27), "ACK / NAK")
arrow((49, 27), (38, 27), "ACK / NAK")
arrow((111, 44), (111, 50), "in-order bytes", dx=10, dy=-0.6)
for x in (19, 55, 100):
    arrow((x, 20), (x, 13), color=MUTED, ls=":")
arrow((60, 7), (70, 7), color=MUTED)
save(fig, ROOT / "docs" / "architecture.png")
print("docs/architecture.png written")

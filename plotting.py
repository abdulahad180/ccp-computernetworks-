"""All matplotlib figures. Reads simulation results; contains no protocol logic."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

BLUE, ORANGE, AQUA, RED = "#257de0", "#f47230", "#00b894", "#dc3c3d"
INK, MUTED, GRID = "#191919", "#666666", "#e4e4e4"

plt.rcParams.update({
    "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "axes.edgecolor": "#bbbbbb",
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.spines.top": False,
    "axes.spines.right": False, "axes.titlelocation": "left", "axes.titleweight": "bold",
    "axes.titlesize": 11, "figure.dpi": 110, "savefig.dpi": 170, "savefig.bbox": "tight",
})


def save(fig, path):
    fig.savefig(path)
    plt.close(fig)


def scenario_bars(rows, metric, title, unit, fmt, path):
    """One panel per scenario, one bar per protocol, value written on every bar."""
    scenarios = list(dict.fromkeys(r["scenario"] for r in rows))
    fig, axes = plt.subplots(2, 2, figsize=(10, 6.2))
    for ax, name in zip(axes.flat, scenarios):
        part = [r for r in rows if r["scenario"] == name]
        values = [float(r[metric]) for r in part]
        ax.barh(range(len(part)), values, height=0.6, color=BLUE)
        top = max(values) or 1
        for y, (r, v) in enumerate(zip(part, values)):
            note = "  (data missing)" if float(r["delivery_ratio"]) < 0.9995 else ""
            ax.text(v + top * 0.015, y, fmt(v) + note, va="center", fontsize=9)
        ax.set_yticks(range(len(part)), [r["protocol"] for r in part])
        ax.invert_yaxis()
        ax.set_xlim(0, top * 1.42)
        ax.set_title(f"{name}: {part[0]['description']}")
        ax.set_xlabel(unit)
        ax.tick_params(length=0)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
    fig.suptitle(title, x=0.01, ha="left", fontsize=13, fontweight="bold")
    fig.tight_layout()
    save(fig, path)


def cwnd_plot(result, path, title="TCP congestion window over time"):
    mss = result.config.mss
    w = result.windows
    t = [s.time for s in w]
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.step(t, [s.cwnd / mss for s in w], where="post", color=BLUE, lw=2, label="cwnd")
    ax.step(t, [s.ssthresh / mss for s in w], where="post", color=ORANGE, lw=2, ls="--", label="ssthresh")
    for event, marker, color in (("fast retransmit", "v", INK), ("timeout", "X", RED)):
        pts = [s for s in w if s.event == event]
        if pts:
            ax.scatter([s.time for s in pts], [s.cwnd / mss for s in pts], marker=marker, s=75,
                       color=color, edgecolor="white", zorder=5, label=event)
    ax.set(xlabel="simulated time (ms)", ylabel="window (MSS)", title=title)
    ax.set_ylim(bottom=0)
    ax.grid(color=GRID, lw=0.8)
    ax.legend(frameon=False, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.13))
    save(fig, path)


def rwnd_plot(result, path, title="TCP flow control: advertised window over time"):
    w = result.windows
    t = [s.time for s in w]
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.step(t, [s.rwnd for s in w], where="post", color=BLUE, lw=2, label="rwnd advertised by receiver")
    ax.step(t, [s.in_flight for s in w], where="post", color=AQUA, lw=1.6, ls="--", label="bytes in flight")
    stalls = [s for s in w if s.event == "stall"]
    ax.scatter([s.time for s in stalls], [0] * len(stalls), marker="X", s=70, color=RED,
               edgecolor="white", zorder=5, clip_on=False, label="sender stalls (rwnd = 0)")
    ax.set(xlabel="simulated time (ms)", ylabel="bytes", title=title)
    ax.set_ylim(bottom=0)
    ax.grid(color=GRID, lw=0.8)
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.13))
    save(fig, path)


def packet_timeline(result, path, title, t_max=None):
    """Ladder diagram: sender lane on the left, receiver lane on the right, time downwards."""
    packets = [p for p in result.packets if t_max is None or p.t_send <= t_max]
    end = max(p.t_arrive for p in packets)
    fig, ax = plt.subplots(figsize=(9, 10.5))
    for x in (0, 1):
        ax.axvline(x, color=INK, lw=1.6)
    for p in packets:
        x0, x1 = (0, 1) if p.direction == "data" else (1, 0)
        color = AQUA if p.direction == "ack" else ORANGE if p.retransmit else BLUE
        bad = p.fate != "ok"
        if bad:
            color = RED
        t1 = p.t_arrive
        if p.fate in ("lost", "overflow"):       # stop the arrow in mid-channel
            x1 = 0.5
            t1 = (p.t_send + p.t_arrive) / 2
        ax.annotate("", xy=(x1, t1), xytext=(x0, p.t_send),
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=1.4,
                                    ls="--" if p.fate == "corrupt" else "-", shrinkA=0, shrinkB=0))
        if p.fate in ("lost", "overflow"):
            ax.plot(x1, t1, "X", color=RED, ms=9)
        text = p.label + (" (resent)" if p.retransmit else "")
        text += {"lost": " LOST", "corrupt": " CORRUPT", "overflow": " QUEUE DROP"}.get(p.fate, "")
        ax.text(-0.02 if x0 == 0 else 1.02, p.t_send, text, ha="right" if x0 == 0 else "left",
                va="center", fontsize=7.5)
    ax.set_xlim(-0.36, 1.3)
    ax.set_ylim(end * 1.01, -end * 0.02)
    ax.set_xticks([0, 1], ["SENDER", "RECEIVER"])
    ax.xaxis.tick_top()
    ax.tick_params(length=0)
    ax.set_ylabel("simulated time (ms)")
    ax.spines[:].set_visible(False)
    ax.set_title(title, pad=30)
    ax.legend(handles=[Line2D([], [], color=BLUE, label="data"),
                       Line2D([], [], color=ORANGE, label="retransmission"),
                       Line2D([], [], color=AQUA, label="ACK"),
                       Line2D([], [], color=RED, marker="X", label="lost"),
                       Line2D([], [], color=RED, ls="--", label="corrupted")],
              frameon=False, ncol=5, loc="upper center", bbox_to_anchor=(0.5, -0.01))
    save(fig, path)

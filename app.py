"""Streamlit dashboard. Uses the tlsim engine; contains no protocol logic."""
from dataclasses import asdict

import altair as alt
import pandas as pd
import streamlit as st

from tlsim import PROTOCOLS, ConfigError, SimConfig, simulate

BLUE, ORANGE, AQUA, RED = "#257de0", "#f47230", "#00b894", "#dc3c3d"
KINDS = {"data": BLUE, "retransmission": ORANGE, "ACK / control reply": AQUA, "lost or corrupted": RED}

st.set_page_config(page_title="Transport Layer Simulator", layout="wide")
st.title("Transport Layer Protocol Simulator")

with st.sidebar:
    st.header("Settings")
    protocol = st.selectbox("Protocol", list(PROTOCOLS), index=list(PROTOCOLS).index("gbn"),
                            format_func=lambda k: PROTOCOLS[k].name)
    size = st.number_input("Message size (bytes)", 1, 500_000, 12_000, 1000)
    mss = st.number_input("MSS (bytes)", 50, 10_000, 1000, 50)
    c1, c2 = st.columns(2)
    src_port = c1.number_input("Source port", 1, 65535, 5000)
    dst_port = c2.number_input("Destination port", 1, 65535, 80)
    window = st.slider("Window size N (GBN, SR)", 1, 32, 4)
    st.subheader("Network conditions")
    loss = st.slider("Packet loss %", 0, 60, 10)
    corrupt = st.slider("Corruption %", 0, 60, 5)
    ack_loss = st.slider("ACK loss %", 0, 60, 10)
    delay = st.slider("One-way delay (ms)", 5, 500, 50, 5)
    capacity = st.slider("Network capacity (segments per RTT, 0 = unlimited)", 0, 50, 0)
    st.subheader("Receiver")
    rcv_buffer = st.number_input("Receiver buffer (bytes)", 50, 65535, 65535)
    read_rate = st.number_input("Application read rate (bytes/ms, 0 = instant)", 0, 5000, 0)
    seed = st.number_input("Random seed", 0, 1_000_000, 1)


def config():
    return SimConfig(size=int(size), mss=int(mss), src_port=int(src_port), dst_port=int(dst_port),
                     window=window, loss=loss / 100, corrupt=corrupt / 100, ack_loss=ack_loss / 100,
                     delay=float(delay), capacity=capacity, rcv_buffer=int(rcv_buffer),
                     read_rate=float(read_rate), seed=int(seed))


try:
    result = simulate(protocol, config())
except ConfigError as e:
    st.error(f"These settings do not work together: {e}")
    st.stop()

m = result.metrics
cards = st.columns(6)
cards[0].metric("Data intact", "Yes" if m.intact else "No")
cards[1].metric("Segments sent", m.segments_sent)
cards[2].metric("Retransmissions", m.retransmissions)
cards[3].metric("Completion time", f"{m.completion_ms:,.0f} ms")
cards[4].metric("Throughput", f"{m.throughput_kbps:,.0f} kbit/s")
cards[5].metric("Efficiency", f"{m.efficiency:.0%}")
for note in dict.fromkeys(result.notes):
    st.warning(note)

tab_time, tab_log, tab_win, tab_cmp = st.tabs(
    ["Packet timeline", "Event log and metrics", "TCP windows", "Compare protocols"])


def timeline(packets):
    rows = []
    for p in packets:
        forward = p.direction == "data"
        x0, x1, t1 = (0, 1, p.t_arrive) if forward else (1, 0, p.t_arrive)
        if p.fate in ("lost", "overflow"):          # the arrow ends in mid-channel
            x1, t1 = 0.5, (p.t_send + p.t_arrive) / 2
        kind = ("lost or corrupted" if p.fate != "ok" else "ACK / control reply" if not forward
                else "retransmission" if p.retransmit else "data")
        rows.append(dict(x0=x0, x1=x1, t0=p.t_send, t1=t1, kind=kind, packet=p.label, fate=p.fate,
                         left=p.label if forward else "", right="" if forward else p.label,
                         bytes=p.length))
    df = pd.DataFrame(rows)
    top, end = df.t0.min(), max(df.t0.max(), df.t1.max())
    x = alt.X("x0:Q", scale=alt.Scale(domain=[-0.15, 1.15]), axis=None)
    y = alt.Y("t0:Q", title="simulated time (ms)", scale=alt.Scale(domain=[end, top], nice=False),
              axis=alt.Axis(grid=False))
    color = alt.Color("kind:N", title=None, scale=alt.Scale(domain=list(KINDS), range=list(KINDS.values())),
                      legend=alt.Legend(orient="top"))
    tip = ["packet", "kind", "fate", "bytes", alt.Tooltip("t0:Q", title="sent (ms)", format=".1f"),
           alt.Tooltip("t1:Q", title="ends (ms)", format=".1f")]
    base = alt.Chart(df)
    lanes = alt.Chart(pd.DataFrame(
        {"x0": [0, 1], "t0": [top, top], "t1": [end, end]})).mark_rule(
        color="#191919", strokeWidth=2).encode(x=x, y=y, y2="t1:Q")
    lines = base.mark_rule(strokeWidth=2).encode(x=x, x2="x1:Q", y=y, y2="t1:Q", color=color, tooltip=tip)
    heads = base.mark_point(filled=True, size=75, opacity=1).encode(
        x="x1:Q", y="t1:Q", color=color, tooltip=tip,
        shape=alt.Shape("fate:N", legend=None, scale=alt.Scale(
            domain=["ok", "lost", "overflow", "corrupt"], range=["circle", "cross", "cross", "square"])))
    left = base.mark_text(align="right", dx=-8, fontSize=11).encode(x="x0:Q", y="t0:Q", text="left:N")
    right = base.mark_text(align="left", dx=8, fontSize=11).encode(x="x0:Q", y="t0:Q", text="right:N")
    height = min(2200, max(480, 28 * len(df)))
    return (lanes + lines + heads + left + right).properties(height=height)


with tab_time:
    if result.packets:
        last = max(p.t_send for p in result.packets)
        start = 0.0
        shown = result.packets
        if len(shown) > 60:
            span = 60 * last / len(shown)
            start = st.slider("Start of the visible time range (ms)", 0.0, float(last), 0.0)
            shown = [p for p in shown if start <= p.t_send <= start + span]
        st.markdown("**Sender** on the left, **receiver** on the right, time runs downwards. "
                    "A cross is a lost packet and a square is a corrupted one. Hover for details.")
        if shown:
            st.altair_chart(timeline(shown), width="stretch")
        else:
            st.info("No packets were sent in this time range.")

with tab_log:
    left, right = st.columns([3, 1])
    log = pd.DataFrame([asdict(r) for r in result.rows]).astype({"seq": "Int64", "ack": "Int64"})
    actions = left.multiselect("Show only these actions", sorted(log.action.unique()))
    view = log[log.action.isin(actions)] if actions else log
    left.dataframe(view, width="stretch", height=520, hide_index=True)
    left.download_button("Download log as CSV", log.to_csv(index=False), f"{protocol}_log.csv", "text/csv")
    right.markdown("**All metrics**")
    right.dataframe(pd.DataFrame({"value": {k.replace("_", " "): f"{v:.3f}" if isinstance(v, float) else str(v)
                                            for k, v in m.as_dict().items()}}), width="stretch", height=600)

with tab_win:
    if not result.windows:
        st.info("Choose TCP in the sidebar to see cwnd, ssthresh and rwnd.")
    else:
        w = pd.DataFrame([asdict(s) for s in result.windows])

        def window_chart(columns, colors, scale, unit, event_y, events):
            long = w.melt("time", list(columns), "window", "value")
            long["value"] /= scale
            long["window"] = long["window"].map(columns)
            col = alt.Color("window:N", title=None, legend=alt.Legend(orient="top"),
                            scale=alt.Scale(domain=list(columns.values()), range=colors))
            chart = alt.Chart(long).mark_line(interpolate="step-after", strokeWidth=2).encode(
                x=alt.X("time:Q", title="simulated time (ms)"), y=alt.Y("value:Q", title=unit), color=col,
                strokeDash=alt.StrokeDash("window:N", legend=None, scale=alt.Scale(
                    domain=list(columns.values()), range=[[1, 0], [6, 4]])),
                tooltip=["window", alt.Tooltip("time:Q", format=".1f"), alt.Tooltip("value:Q", format=".2f")])
            ev = w[w.event.isin(events)].assign(y=lambda d: d[event_y] / scale)
            if ev.empty:
                return chart.properties(height=300)
            marks = alt.Chart(ev).mark_point(filled=True, size=110, opacity=1, color=RED).encode(
                x="time:Q", y="y:Q", shape=alt.Shape("event:N", title="event", legend=alt.Legend(orient="top")),
                tooltip=["event", alt.Tooltip("time:Q", format=".1f")])
            return alt.layer(chart, marks).resolve_scale(shape="independent").properties(height=300)

        st.subheader("Congestion control")
        st.altair_chart(window_chart({"cwnd": "cwnd", "ssthresh": "ssthresh"}, [BLUE, ORANGE], mss, "MSS",
                                     "cwnd", ["timeout", "fast retransmit"]), width="stretch")
        st.subheader("Flow control")
        st.altair_chart(window_chart({"rwnd": "rwnd", "in_flight": "bytes in flight"}, [BLUE, AQUA], 1, "bytes",
                                     "rwnd", ["stall"]), width="stretch")

with tab_cmp:
    st.markdown("Every protocol runs with the current sidebar settings and the same seed.")
    table = pd.DataFrame([simulate(k, config()).metrics.as_dict() for k in PROTOCOLS])
    choices = {"completion_ms": "Completion time (ms)", "retransmissions": "Retransmissions",
               "throughput_kbps": "Throughput (kbit/s)", "efficiency": "Efficiency", "delivery_ratio": "Delivery ratio"}
    metric = st.selectbox("Measure", list(choices), format_func=choices.get)
    table["result"] = table.intact.map({True: "data intact", False: "data missing or wrong"})
    bars = alt.Chart(table).mark_bar(height=18, cornerRadiusEnd=4).encode(
        y=alt.Y("protocol:N", sort=None, title=None), x=alt.X(f"{metric}:Q", title=choices[metric]),
        color=alt.Color("result:N", title=None, legend=alt.Legend(orient="top"),
                        scale=alt.Scale(domain=["data intact", "data missing or wrong"], range=[BLUE, "#b5b5b5"])),
        tooltip=["protocol", "result", alt.Tooltip(f"{metric}:Q", format=",.2f")])
    labels = bars.mark_text(align="left", dx=4, color="#191919").encode(
        text=alt.Text(f"{metric}:Q", format=",.2f" if metric in ("efficiency", "delivery_ratio") else ",.0f"),
        color=alt.value("#191919"))
    st.altair_chart((bars + labels).properties(height=330), width="stretch")
    st.dataframe(table[["protocol", "intact", "segments_sent", "retransmissions", "loss_rate", "completion_ms",
                        "throughput_kbps", "efficiency", "delivery_ratio"]].round(3), width="stretch", hide_index=True)

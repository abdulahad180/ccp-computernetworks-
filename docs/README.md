# Transport Layer Protocol Simulator: user guide

Simulates a file transfer over an unreliable network with UDP, RDT 1.0 to 3.0, Go-Back-N, Selective Repeat and TCP. Everything runs locally with a simulated clock. No real network traffic is created.

| Group member | Registration number |
|---|---|
| Abdul Ahad | B24F0395AI248 |
| Hamdan Rabbani | B24F2001AI245 |
| Abdul Moiz | B24F1008AI241 |

BS AI (BAI24F), Section Green, Fifth Semester. Computer Networks COMP-232, instructor Syed Adil Ibrar Kazmi.

## Install

You need Python 3.10 or newer. The simulator and its tests use only the standard library. The graphs, dashboard and report need extra packages:

```
python -m pip install -r requirements.txt
```

Run all commands from the project folder (the one that contains `main.py`).

## Quick start

```
python main.py --protocol gbn --size 20000 --mss 1000 --loss 0.1 --corrupt 0.05 --ack-loss 0.1 --window 4 --seed 1
python -m streamlit run app.py
```

The second command opens the dashboard at http://localhost:8501. Press Ctrl+C in the terminal to stop it.

## Commands

| Command | What it does |
|---|---|
| `python main.py --protocol NAME` | simulates one transfer, prints the timeline and metrics |
| `python main.py --demo checksum` | shows a clean segment, a detected error and an undetected error |
| `python main.py --demo mux` | shows UDP and TCP demultiplexing with three clients |
| `python main.py --demo compare` | runs all protocols on the same settings |
| `python main.py --help` | lists all options and defaults |
| `python experiments.py` | runs the four scenarios, writes tables and graphs to `results/` |
| `python -m unittest` | runs all tests |
| `python -m streamlit run app.py` | starts the dashboard |

`NAME` is one of `udp`, `rdt1.0`, `rdt2.0`, `rdt2.1`, `rdt2.2`, `rdt3.0`, `gbn`, `sr`, `tcp`.

Each transfer also saves its full log in `outputs/`, as `NAME_seedN_log.csv` and `NAME_seedN_run.txt`. A new run with the same protocol and seed replaces these files.

## Options of main.py

Probabilities go from 0 to 1, so 0.1 means 10%. Times are simulated milliseconds.

| Option | Default | Meaning |
|---|---|---|
| `--size` | 20000 | message size in bytes |
| `--message` | none | send this text instead of generated data |
| `--file` | none | send the contents of a local file |
| `--mss` | 1000 | largest payload of one segment, in bytes |
| `--src-port`, `--dst-port` | 5000, 80 | port numbers |
| `--loss` | 0 | probability that a data segment is lost |
| `--corrupt` | 0 | probability that a segment gets a bit error (data and ACKs) |
| `--ack-loss` | 0 | probability that an ACK is lost |
| `--ack-corrupt` | same as `--corrupt` | separate corruption probability for ACKs |
| `--delay` | 50 | one-way delay |
| `--jitter` | 0 | largest random extra delay |
| `--reorder` | 0 | probability that a segment is overtaken by later ones |
| `--bandwidth` | 1 | speed of the sender's link in Mbit/s |
| `--capacity` | 0 | bottleneck capacity in segments per RTT, 0 = unlimited |
| `--queue` | automatic | queue length of the bottleneck router |
| `--window` | 4 | window N of Go-Back-N and Selective Repeat |
| `--seq-space` | automatic | number of sequence numbers for these two |
| `--timeout` | automatic | retransmission timeout (for TCP: the initial value) |
| `--ssthresh` | 8 | first slow start threshold of TCP, in segments |
| `--rcv-buffer` | 65535 | receiver buffer in bytes, at least one MSS |
| `--read-rate` | 0 | reading speed of the application in bytes/ms, 0 = instant |
| `--seed` | 1 | random seed, the same seed repeats the same run |
| `--rows` | 60 | printed timeline rows, 0 = all |
| `--no-headers` | off | hides the TCP header listing |

## Reading the timeline

The sender is on the left and the receiver on the right. `------->` is a segment leaving the sender, `<-------` is a reply, `--X` is a dropped packet and `~~!~~` is a damaged one. For Go-Back-N and Selective Repeat, `[2..5] next=6` means that the window covers packets 2 to 5 and packet 6 is sent next. For TCP, `cwnd`, `ssth` and `rwnd` are given in segments.

## Rebuild the report

```
python experiments.py
python scripts/draw_architecture.py
python scripts/capture_terminal.py
python scripts/capture_dashboard.py
python scripts/build_report.py
powershell -ExecutionPolicy Bypass -File scripts/finish_docx.ps1
```

The last command is optional. It needs Microsoft Word, fills the contents list and exports `docs/REPORT.pdf`.

The dashboard screenshots need a browser for Playwright: `python -m playwright install chromium`. Without it, the script uses Microsoft Edge.

Edit the report text in `scripts/report_template.md`. `build_report.py` overwrites `docs/REPORT.md` and `docs/REPORT.docx`.

## Problems

| Message | Solution |
|---|---|
| `Selective Repeat needs window <= half of the sequence space` | lower `--window` or raise `--seq-space` |
| `receiver buffer must be between one MSS and 65535 bytes` | raise `--rcv-buffer` or lower `--mss` |
| `STALLED` note after a run | expected for RDT 2.0 to 2.2 with loss, as they have no timer |
| `No module named streamlit` | run the install command above |

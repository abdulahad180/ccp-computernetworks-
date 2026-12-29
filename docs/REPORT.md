# Design and Development of a Transport Layer Protocol Simulator and Network Communication Analyzer

**Pak-Austria Fachhochschule: Institute of Applied Sciences and Technology, Mang, Haripur, KPK**

**Complex Computing Problem (CCP) Report**

| Item | Detail |
|---|---|
| Course | Computer Networks (COMP-232) |
| Instructor | Syed Adil Ibrar Kazmi |
| Program | BS AI (BAI24F), Section Green, Fifth Semester |

| Group member | Registration number |
|---|---|
| Abdul Ahad | B24F0395AI248 |
| Hamdan Rabbani | B24F2001AI245 |
| Abdul Moiz | B24F1008AI241 |

---

## 1. Summary

We built a simulator that sends a file from one application process to another over an unreliable network. It implements UDP, RDT 1.0 to 3.0, Go-Back-N, Selective Repeat and a simplified TCP. The user controls loss, corruption, ACK loss, delay, receiver buffer and network capacity, and sees every packet, timer and window change.

We compared five protocols in four network scenarios, with five random seeds each. The main findings are:

- Every protocol with sequence numbers, ACKs and a timer delivered the file byte for byte in all runs. UDP lost data whenever the network did.
- With 10% loss and 5% corruption, Selective Repeat was the fastest reliable protocol (1,671 ms). Go-Back-N needed 51.6 retransmissions against 9.6 for Selective Repeat.
- When only ACKs were lost, the order reversed. Go-Back-N finished in 2,206 ms and Selective Repeat in 5,007 ms, because cumulative ACKs hide lost ACKs.
- With a small receiver buffer and limited capacity, TCP was the fastest reliable protocol (2,817 ms) and needed no retransmissions, because it adapts its sending rate.

## 2. Problem statement and use case

Applications need data to reach the right process, complete and in order. The network layer below offers no such promise: packets can be lost, damaged, delayed or reordered, and both the receiver and the network can be overloaded. The problem is to model how transport protocols deal with these failures, and to measure what each solution costs.

**Use case.** A sender process on host 10.0.0.1 (port 5000) transfers a file to a receiver process on host 10.0.0.2 (port 80). The file is generated data, a text message, or a local file. The same transfer is repeated over UDP and over TCP to compare best-effort with reliable delivery.

## 3. Objectives, assumptions and requirements

### 3.1 Objectives

1. Implement segmentation, reassembly, multiplexing, demultiplexing and the Internet checksum.
2. Implement RDT 1.0 to 3.0, Go-Back-N and Selective Repeat, and show the flaw that each version fixes.
3. Model a TCP connection with handshake, flow control, congestion control and teardown.
4. Measure and compare the protocols under controlled, repeatable conditions.
5. Make the behaviour visible in a command line timeline, in graphs and in a dashboard.

### 3.2 Assumptions

- Data flows in one direction. ACKs flow in the other.
- Time is simulated. No real packet is sent, so results do not depend on the computer.
- The sender's link runs at 1 Mbit/s and the one-way delay is 50 ms unless stated otherwise.
- Each bit error flips one bit. The checksum always detects a single flipped bit.
- Packets stay in order unless reordering is switched on.
- The bottleneck router has a short first-in, first-out queue and drops packets that do not fit.

### 3.3 User requirements

| ID | The user can | Where |
|---|---|---|
| R1 | choose message size, segment size and ports | all interfaces |
| R2 | choose one of nine protocols | all interfaces |
| R3 | set loss, corruption, ACK loss, delay and capacity | all interfaces |
| R4 | limit the receiver buffer and reading speed | all interfaces |
| R5 | see packets, ACKs, timers and windows over time | timeline and event log |
| R6 | compare protocols with measured results | `experiments.py`, dashboard |
| R7 | repeat any run exactly | `--seed` |

## 4. Architecture

![Figure 1. System architecture, from the sending application to the receiving application](architecture.png)

Figure 1 shows the path of the data. The application hands bytes to the transport layer, which cuts them into segments, adds ports, numbers and a checksum, and applies the protocol rules. The channel delays, damages or drops segments. At the receiver, a socket is found from the port numbers, the checksum is verified, and in-order data is passed to the application.

**Event-driven design.** A scheduler keeps future events in a priority queue and jumps from one to the next. This makes a run fast and exactly repeatable. We preferred it to real sockets and threads, where timing changes on every run and packet loss is hard to control.

**Separation of concerns.** Each protocol only defines three things: how to start, what the receiver does with a segment, and what the sender does with feedback. The channel, timers, logging and metrics are shared, so every protocol is measured in the same way. The command line, experiments and dashboard all call the same `simulate()` function.

## 5. Module design and algorithms

| Module | Responsibility |
|---|---|
| `segment.py` | segment fields, segmentation, reassembly |
| `checksum.py` | 16-bit Internet checksum and its demonstration |
| `mux.py` | socket tables for UDP and TCP |
| `channel.py` | loss, corruption, delay, reordering, bottleneck queue |
| `events.py` | simulated clock, timers, event log |
| `application.py` | sending data, receive buffer, reading speed |
| `udp.py`, `rdt.py`, `gbn.py`, `sr.py`, `tcp.py` | protocol logic |
| `metrics.py` | performance measures |

### 5.1 Segmentation and reassembly

The message is cut into pieces of at most one MSS. TCP numbers each piece by its first byte, so the receiver can sort pieces, ignore duplicates and detect gaps.

### 5.2 Checksum

```
sum = 0
for each 16-bit word w in pseudo-header + header + data:
    sum = sum + w, add any carry back into sum
checksum = NOT sum
receiver: accept if sum of all words + checksum == 0xFFFF
```

The checksum detects every single-bit error. It misses errors that cancel out, for example +1 in one word and -1 in another. Figure 10 shows both cases.

### 5.3 Multiplexing and demultiplexing

UDP finds the socket from the destination port alone. TCP uses four values: source IP, source port, destination IP and destination port. In Figure 11, three clients send to port 80. They share one UDP socket but get three separate TCP sockets, even though two of them use the same source port.

### 5.4 UDP

The sender adds an 8-byte header and sends at once. The receiver drops damaged datagrams. There is no connection, ACK or retransmission.

### 5.5 RDT 1.0 to 3.0

These protocols send one packet and wait. The final version works as follows:

```
sender:                                 receiver:
  send packet(seq), start timer           if damaged or wrong seq:
  on correct ACK(seq):                        resend last ACK
      stop timer, seq = 1 - seq           else:
      send next packet                        deliver, send ACK(seq)
  on damaged or duplicate ACK: ignore         expected = 1 - expected
  on timeout: resend packet
```

RDT 2.0 has a flaw. If an ACK is damaged, the sender must resend, and the receiver cannot tell that the packet is a copy. Figure 12 shows this happening: the file arrives with duplicated data. Sequence numbers fix it in RDT 2.1.

### 5.6 Go-Back-N

```
sender: send while next < base + N
  on ACK(n): base = n + 1; restart timer (stop it if nothing is in flight)
  on timeout: resend every packet from base to next - 1
receiver: if in order and undamaged: deliver, expected += 1
          always send ACK(expected - 1)
```

### 5.7 Selective Repeat

```
sender: send while next < base + N; one timer per packet
  on ACK(n): mark n; slide base over all marked packets
  on timeout(n): resend only packet n
receiver: if n is in the window: buffer it, send ACK(n),
              deliver all consecutive packets from rcv_base
          if n was delivered before: send ACK(n) again
```

The window may be at most half of the sequence number space. Otherwise the receiver could mistake an old packet for a new one. The simulator rejects such settings.

### 5.8 TCP

**Connection.** SYN, SYN+ACK and ACK open the connection, and FIN segments close each direction. SYN and FIN each use one sequence number. All of them are resent if they are lost.

**Flow control.** The receiver advertises its free buffer space (rwnd). When rwnd reaches zero the sender stops, and it continues after a window update. A probe timer prevents a deadlock if that update is lost.

**Congestion control.**

```
effective window = min(cwnd, rwnd)
new ACK:            if cwnd < ssthresh: cwnd += 1 MSS          (slow start)
                    else:               cwnd += MSS*MSS/cwnd   (congestion avoidance)
3 duplicate ACKs:   ssthresh = in-flight / 2; resend the missing segment
                    cwnd = ssthresh + 3 MSS, then ssthresh when recovered
timeout:            ssthresh = in-flight / 2; cwnd = 1 MSS; double the timeout
```

This is TCP Reno with the NewReno rule for several losses in one window. The timeout is computed from measured round-trip times. Its lower limit is three base round trips, which plays the role of the 1-second minimum in RFC 6298.

## 6. Protocol comparison

### 6.1 RDT versions

| Version | Channel problem handled | New mechanism | Remaining weakness |
|---|---|---|---|
| RDT 1.0 | none | none | any error reaches the application |
| RDT 2.0 | damaged data | checksum, ACK and NAK | damaged ACK causes duplicates |
| RDT 2.1 | damaged data and ACKs | sequence numbers 0 and 1 | stops forever if a packet is lost |
| RDT 2.2 | same as 2.1 | duplicate ACK instead of NAK | stops forever if a packet is lost |
| RDT 3.0 | damage and loss | timer | slow, one packet per round trip |

### 6.2 Go-Back-N and Selective Repeat

| Feature | Go-Back-N | Selective Repeat |
|---|---|---|
| ACK type | cumulative | individual |
| Timers | one, for the oldest packet | one per packet |
| Out-of-order packets | discarded | buffered |
| Resent on timeout | whole window | one packet |
| Maximum window | sequence space - 1 | half of the sequence space |
| Best when | ACKs are lost, simple receiver | data is lost, long delay |

### 6.3 UDP and TCP

| Feature | UDP | TCP |
|---|---|---|
| Connection | none | three-way handshake |
| Delivery | best effort | complete and in order |
| Header | 8 bytes | 20 bytes or more |
| Flow and congestion control | none | rwnd and cwnd |
| Socket found by | destination port | 4-tuple |
| Suitable for | voice, live video, DNS queries | file download, web, email |

A voice call prefers UDP because a late sample is useless, so waiting for a retransmission does more harm than a short gap. A file download needs TCP because one missing byte can make the file useless.

## 7. Test cases

The project has 49 automated tests, all passing (Figure 19). The table below was filled by running each case while building this report.

| No. | Test case | Expected | Actual | Result | Evidence |
|---|---|---|---|---|---|
| 1 | Checksum: clean, one flipped bit, two offsetting errors | ACCEPT, DROP, ACCEPT | ACCEPT, DROP, ACCEPT | Pass | Figure 10 |
| 2 | Three clients send to port 80 | 1 UDP socket, 3 TCP sockets | 1 UDP, 3 TCP | Pass | Figure 11 |
| 3 | UDP with 20% loss | data missing, no retransmission | 85% delivered, 0 resent | Pass |  |
| 4 | RDT 2.0 with damaged ACKs | duplicated data | 8000 bytes received, 5000 sent | Pass | Figure 12 |
| 5 | RDT 2.1 and 2.2 with 30% corruption, 20 runs | 20 intact | 20 intact | Pass |  |
| 6 | RDT 2.2 with packet loss | stalls, no timer | stalled | Pass |  |
| 7 | RDT 3.0: 20% loss, 10% corruption, 20% ACK loss, 20 runs | 20 byte-exact files | 20 byte-exact | Pass | Figure 13 |
| 8 | Go-Back-N: 20% loss, 10% corruption, 20% ACK loss, 20 runs | 20 byte-exact files | 20 byte-exact | Pass | Figure 14 |
| 9 | Selective Repeat: 20% loss, 10% corruption, 20% ACK loss, 20 runs | 20 byte-exact files | 20 byte-exact | Pass | Figure 15 |
| 10 | TCP: 20% loss, 10% corruption, 20% ACK loss, 20 runs | 20 byte-exact files | 20 byte-exact | Pass |  |
| 11 | TCP handshake numbers | each side acknowledges ISN + 1 | SYN 7811, ACK 7812; SYN 6880, ACK 6881 | Pass | Figure 16 |
| 12 | TCP with slow reader | stall at rwnd = 0, then resume, no drops | 17 stalls, 17 resumes, 0 drops | Pass | Figure 17 |
| 13 | TCP slow start, cwnd per round trip | 1, 2, 4, 8, 16 | 1, 2, 4, 8, 16 | Pass | Figure 16 |

## 8. Results and analysis

### 8.1 Method

Each protocol sent 40,000 bytes in 40 segments of 1,000 bytes. Go-Back-N and Selective Repeat used a window of 8. Values are means over seeds 1 to 5. Completion time is the moment the receiving application reads the last byte.

| Scenario | Settings |
|---|---|
| A | ideal channel |
| B | 10% packet loss and 5% corruption (data and ACKs) |
| C | 20% ACK loss, one-way delay 200 ms |
| D | receiver buffer 4,000 bytes, reading 25 bytes/ms, capacity 5 segments per RTT |

A and D contain no random events, so all five seeds give the same result there. "Loss rate" counts packets lost in the channel or dropped by the full router queue. Damaged packets and packets refused by a full receiver buffer are counted separately in `results.csv`.

| Scenario | Protocol | Sent | Retx | Loss rate | Time (ms) | Throughput (kbit/s) | Efficiency | Delivery | Intact runs |
|---|---|---|---|---|---|---|---|---|---|
| A | UDP | 40.0 | 0.0 | 0.0% | 373 | 858.9 | 100.0% | 100.0% | 5/5 |
| A | RDT 3.0 | 40.0 | 0.0 | 0.0% | 4283 | 74.7 | 100.0% | 100.0% | 5/5 |
| A | Go-Back-N | 40.0 | 0.0 | 0.0% | 549 | 583.3 | 100.0% | 100.0% | 5/5 |
| A | Selective Repeat | 40.0 | 0.0 | 0.0% | 549 | 583.3 | 100.0% | 100.0% | 5/5 |
| A | TCP | 40.0 | 0.0 | 0.0% | 866 | 369.7 | 100.0% | 100.0% | 5/5 |
| B | UDP | 40.0 | 0.0 | 8.5% | 371 | 750.4 | 87.0% | 87.0% | 0/5 |
| B | RDT 3.0 | 48.6 | 8.6 | 9.0% | 5783 | 55.5 | 82.4% | 100.0% | 5/5 |
| B | Go-Back-N | 91.6 | 51.6 | 9.2% | 2928 | 118.3 | 45.4% | 100.0% | 5/5 |
| B | Selective Repeat | 49.6 | 9.6 | 9.2% | 1671 | 202.4 | 80.8% | 100.0% | 5/5 |
| B | TCP | 46.0 | 6.0 | 8.1% | 3131 | 124.7 | 87.3% | 100.0% | 5/5 |
| C | UDP | 40.0 | 0.0 | 0.0% | 523 | 612.4 | 100.0% | 100.0% | 5/5 |
| C | RDT 3.0 | 50.6 | 10.6 | 0.0% | 22502 | 14.3 | 79.1% | 100.0% | 5/5 |
| C | Go-Back-N | 41.0 | 1.0 | 0.0% | 2206 | 145.7 | 97.6% | 100.0% | 5/5 |
| C | Selective Repeat | 51.6 | 11.6 | 0.0% | 5007 | 67.3 | 77.8% | 100.0% | 5/5 |
| C | TCP | 40.6 | 0.6 | 0.0% | 3926 | 87.3 | 98.5% | 100.0% | 5/5 |
| D | UDP | 40.0 | 0.0 | 55.0% | 558 | 172.0 | 30.0% | 30.0% | 0/5 |
| D | RDT 3.0 | 40.0 | 0.0 | 0.0% | 5123 | 62.5 | 100.0% | 100.0% | 5/5 |
| D | Go-Back-N | 108.0 | 68.0 | 25.0% | 5084 | 62.9 | 37.0% | 100.0% | 5/5 |
| D | Selective Repeat | 106.0 | 66.0 | 6.6% | 5525 | 57.9 | 37.7% | 100.0% | 5/5 |
| D | TCP | 40.0 | 0.0 | 0.0% | 2817 | 113.6 | 100.0% | 100.0% | 5/5 |

![Figure 2. Completion time per protocol and scenario](../results/completion_ms.png)

![Figure 3. Retransmissions per protocol and scenario](../results/retransmissions.png)

![Figure 4. Useful throughput per protocol and scenario](../results/throughput_kbps.png)

![Figure 5. Delivery ratio per protocol and scenario](../results/delivery_ratio.png)

### 8.2 Scenario A: ideal channel

RDT 3.0 took 4,283 ms and the two pipelined protocols 549 ms, about 8 times faster (Figure 2). RDT 3.0 sends for 8.2 ms and then waits for a round trip of 100 ms, so it uses about 7.5% of the link. TCP took 866 ms. It pays for the handshake and starts with a window of one segment. UDP was fastest because it never waits.

### 8.3 Scenario B: loss and corruption

UDP delivered 87% of the file and no run was complete. Go-Back-N resent 51.6 segments on average, because each loss makes it resend the whole window (Figure 3). Selective Repeat resent only 9.6 and finished in 1,671 ms against 2,928 ms.

TCP resent the fewest segments (6) but took 3,131 ms. It reads every loss as congestion and slows down, although here the losses were random. This is a known weakness of loss-based congestion control on noisy links such as wireless.

Figure 18 and Figure 23 show the same kind of comparison for all nine protocols, from the command line and from the dashboard. RDT 2.0 to 2.2 stop at the first lost packet because they have no timer.

### 8.4 Scenario C: ACK loss and high delay

No data was lost, so every retransmission was unnecessary. Go-Back-N resent 1 segment and TCP 0.6 on average, because a later cumulative ACK also confirms the earlier packets. Selective Repeat resent 11.6: each packet depends on its own ACK. It took 5,007 ms, more than twice the 2,206 ms of Go-Back-N. RDT 3.0 suffered most (22,502 ms), since each round trip now costs 400 ms.

### 8.5 Scenario D: small buffer and limited capacity

UDP ignored both limits. The router dropped 22 of 40 segments and the full receiver buffer refused 6 more, so only 30% of the file arrived.

Go-Back-N and Selective Repeat delivered everything but wasted more than 60% of their transmissions, with efficiencies of 37% and 38%. They failed in different places. Go-Back-N overflowed the router queue (27 drops), while most Selective Repeat drops came from the full receiver buffer (59).

TCP finished in 2,817 ms without any loss. Its rwnd kept at most 4 segments in flight, which also stayed within the network capacity. RDT 3.0 had no loss either, but only because it never has more than one packet in flight.

### 8.6 Congestion window

![Figure 6. cwnd and ssthresh in a transfer of 150 segments over a bottleneck of 10 segments per RTT, with no random loss](../results/cwnd_vs_time.png)

In Figure 6 every loss is caused by the sender itself. Slow start doubles cwnd each round trip (1, 2, 4, 8, 16, 32) until the router queue overflows. Three duplicate ACKs trigger a fast retransmit and ssthresh is halved. During fast recovery each further duplicate ACK adds one segment, which explains the second rise. Several segments of the same window were lost, so the timer expires and cwnd returns to 1 MSS.

After the timeout cwnd grows by only one segment per round trip, although this is still slow start. The receiver already holds most of the following segments, so only one ACK per round trip confirms new data. From about 2,200 ms, congestion avoidance adds about one segment per round trip. The dashboard draws the same curves for any setting (Figure 22).

### 8.7 Receiver window

![Figure 7. Advertised window with a 4,000-byte buffer and an application reading 6 bytes/ms](../results/rwnd_vs_time.png)

In Figure 7 the network is perfect but the application is slow. The buffer fills, rwnd falls to zero and the sender stalls 15 times. Each window update releases one segment. Nothing is dropped, and the transfer runs at the speed of the reader.

### 8.8 Packet timelines

![Figure 8. Go-Back-N: packet 2 is lost, then packets 2, 3, 4 and 5 are all resent](../results/timeline_gbn.png)

![Figure 9. Selective Repeat: packets 2 and 5 are lost and only these two are resent](../results/timeline_sr.png)

Figure 8 and Figure 9 use the same settings and seed. In both runs packets 2 and 5 are lost. Go-Back-N discards packets 3 and 4 although they arrived, and resends 5 packets in total. One of these is packet 7, whose ACK was lost. Selective Repeat buffers the early packets and resends 2. It finishes in 334 ms instead of 422 ms. Figure 14 and Figure 15 show the logs of these two runs. The dashboard offers the same timeline and log interactively (Figure 20, Figure 21).

## 9. Trade-offs

| Choice | Gain | Cost |
|---|---|---|
| UDP instead of a reliable protocol | lowest delay, no state | lost data stays lost |
| Pipelining instead of stop-and-wait | about 8 times faster in scenario A | larger sequence space, buffers |
| Selective Repeat instead of Go-Back-N | few retransmissions when data is lost | receiver buffer, many timers, sensitive to ACK loss |
| TCP congestion control | protects the network and the receiver | slower start, slows down after random loss |
| Short timeout | quick recovery | needless retransmissions |
| Large window | fills a long link | overflows small buffers |

No protocol was best everywhere. The right choice depends on what fails: Selective Repeat for lost data, cumulative ACKs for lost ACKs, and TCP when the receiver or the network is the limit.

## 10. Screenshots and evidence

Terminal images show the unedited output of the command at the top of each image. Dashboard images were captured from the running application.

### 10.1 Terminal

![Figure 10. UDP checksum: clean segment, detected error and undetected error](screenshots/term_checksum.png)

![Figure 11. Demultiplexing: one UDP socket, three TCP sockets](screenshots/term_mux.png)

![Figure 12. RDT 2.0 flaw: damaged ACKs lead to duplicated data](screenshots/term_rdt20_flaw.png)

![Figure 13. RDT 3.0 recovers from a lost ACK and from a lost packet](screenshots/term_rdt30.png)

![Figure 14. Go-Back-N resends the whole window after a timeout](screenshots/term_gbn.png)

![Figure 15. Selective Repeat buffers packets and resends single packets](screenshots/term_sr.png)

![Figure 16. TCP headers, three-way handshake and slow start](screenshots/term_tcp.png)

![Figure 17. TCP flow control: the sender stalls at rwnd = 0 and resumes](screenshots/term_flow.png)

![Figure 18. All nine protocols on the same lossy channel](screenshots/term_compare.png)

![Figure 19. Full automated test run](screenshots/term_unittest.png)

### 10.2 Dashboard

![Figure 20. Dashboard: packet timeline with a lost packet and the Go-Back-N retransmission](screenshots/dash_timeline.png)

![Figure 21. Dashboard: event log and metrics](screenshots/dash_log.png)

![Figure 22. Dashboard: TCP cwnd, ssthresh and rwnd](screenshots/dash_tcp.png)

![Figure 23. Dashboard: comparison of all protocols](screenshots/dash_compare.png)

## 11. Mapping to complex problem attributes

| Attribute | How the project addresses it |
|---|---|
| WP1 Conflicting requirements | Reliability, speed and overhead conflict. Section 9 compares them with measured values. |
| WP2 Depth of analysis | Loss, delay and congestion are modelled separately. Section 8 explains why the ranking changes with the scenario. |
| WP3 Depth of knowledge | Checksum, sequence numbers, timers, sliding windows, flow and congestion control are implemented from their rules. |
| WP4 Familiarity of issues | Interacting failures are studied, such as a lost window update, a damaged ACK and several losses in one window. |
| WP5 Level of problem | There is no standard design for such a simulator. Section 4 justifies ours. |
| WP6 Stakeholders | Learners use the timeline, instructors the demos, developers the comparison, administrators the congestion view. |
| WP7 Consequences | Runs show missing data (UDP), duplicated data (RDT 2.0), overloaded buffers and wasted capacity. |
| WP8 Interdependence | Application, sockets, segments, protocols, channel, metrics and display work together through one engine. |
| WP9 Requirement identification | Event logs and drop counters show the cause of poor performance, for example router queue or receiver buffer in scenario D. |

## 12. Sustainable Development Goals

**SDG 4, Quality Education.** Students can create a failure, watch the protocol react and repeat the run exactly. The simulator needs only a normal computer and free software, with no laboratory network.

**SDG 9, Industry, Innovation and Infrastructure.** Efficient and reliable transport is a basis of digital infrastructure. The experiments show how protocol choice affects wasted capacity: in scenario D the efficiency ranges from 30% for UDP to 100% for TCP.

## 13. Limitations and future improvements

**Limitations**

- Data flows in one direction only, and there is one flow at a time, so fairness between flows is not studied.
- TCP has no selective ACK, delayed ACK or window scaling. The receive window is therefore limited to 65,535 bytes.
- The other reliable protocols use a fixed timeout computed from the known settings. Only TCP measures the round-trip time.
- Each error flips one bit. Burst errors are shown only in the checksum demonstration.
- Five seeds show clear trends but are too few for narrow confidence intervals.

**Future improvements**

- Several competing flows and a fairness measure.
- TCP with selective ACK, and newer congestion control such as CUBIC or BBR.
- Explicit congestion notification in the router.
- A real-time voice model that measures late packets, and an animated timeline.

## 14. Individual contributions

Draft split, **to be confirmed by the group**.

| Member | Registration number | Contribution |
|---|---|---|
| Abdul Ahad | B24F0395AI248 | System architecture, event engine and channel, TCP module with flow and congestion control, dashboard |
| Hamdan Rabbani | B24F2001AI245 | Segmentation and reassembly, multiplexing and demultiplexing, UDP and checksum, RDT 1.0 to 3.0 |
| Abdul Moiz | B24F1008AI241 | Go-Back-N, Selective Repeat, metrics, experiments and graphs, testing, report |

## 15. References

- J. F. Kurose and K. W. Ross, *Computer Networking: A Top-Down Approach*, chapter 3, Transport Layer.
- RFC 768, User Datagram Protocol.
- RFC 1071, Computing the Internet Checksum.
- RFC 5681, TCP Congestion Control.
- RFC 6298, Computing TCP's Retransmission Timer.
- RFC 6582, The NewReno Modification to TCP's Fast Recovery Algorithm.
- RFC 9293, Transmission Control Protocol.

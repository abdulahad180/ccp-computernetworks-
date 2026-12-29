# Five-minute demo script

One normal run and three failure runs. Every member presents at least one.

**Before you start:** open a terminal in the project folder, make the window at least 130 characters wide, and start the dashboard in a second terminal with `python -m streamlit run app.py`. All runs use fixed seeds, so the numbers below will appear exactly.

| Time | Presenter | Part |
|---|---|---|
| 0:00 | Abdul Ahad | Introduction and normal run (TCP) |
| 1:15 | Hamdan Rabbani | Failure 1: lost packet and lost ACK (RDT 3.0) |
| 2:20 | Abdul Moiz | Failure 2: Go-Back-N against Selective Repeat |
| 3:35 | Abdul Ahad | Failure 3: slow receiver and congestion (TCP) |
| 4:30 | Abdul Moiz | Dashboard and conclusion |

## 1. Normal run: TCP (Abdul Ahad)

```
python main.py --protocol tcp --size 15000 --seed 1 --rows 40
```

Say:

- "Our simulator sends a file from one process to another. This is TCP on a perfect network, 15,000 bytes in 15 segments."
- Point at the header list: "SYN has sequence number 7811. The server acknowledges 7812, because SYN uses one number. After the third segment the connection is open."
- Point at cwnd: "It grows 1, 2, 4, 8. That is slow start. At ssthresh, 8, SS changes to CA, congestion avoidance."
- Point at the last line: "The received data equals the sent data, byte for byte."

## 2. Failure 1: lost ACK and lost packet, RDT 3.0 (Hamdan Rabbani)

```
python main.py --protocol rdt3.0 --size 6000 --loss 0.2 --ack-loss 0.2 --seed 2
```

Say:

- "RDT 3.0 sends one packet and waits. At 166.5 ms the ACK of packet 2 is lost."
- "The timer expires at 282.8 ms and the sender resends. The receiver sees sequence number 1 again, discards the duplicate and repeats the ACK. Without sequence numbers the file would contain that data twice."
- "At 499.4 ms a data packet is lost. The same timer repairs it. Two retransmissions, and the file is correct."

If there is time, show the flaw of RDT 2.0:

```
python main.py --protocol rdt2.0 --size 5000 --ack-corrupt 0.3 --seed 1
```

- "Here damaged ACKs cause duplicates: packets 1 and 4 are delivered twice."

## 3. Failure 2: Go-Back-N against Selective Repeat (Abdul Moiz)

```
python main.py --protocol gbn --size 8000 --loss 0.15 --ack-loss 0.1 --delay 40 --window 4 --seed 12
python main.py --protocol sr --size 8000 --loss 0.15 --ack-loss 0.1 --delay 40 --window 4 --seed 12
```

Say:

- "Both runs lose packets 2 and 5. Go-Back-N discards packets 3 and 4 because they are out of order. After the timeout at 277.7 ms it resends 2, 3, 4 and 5."
- "Selective Repeat writes BUFFER for the early packets and resends only 2 and 5."
- "Go-Back-N needs 5 retransmissions and 422 ms, Selective Repeat needs 2 and 334 ms."
- "This is not always so. When only ACKs are lost, Go-Back-N wins, because its ACKs are cumulative. Our scenario C shows this."

## 4. Failure 3: slow receiver, then congestion (Abdul Ahad)

```
python main.py --protocol tcp --size 8000 --rcv-buffer 2000 --read-rate 5 --no-headers
```

- "The buffer holds two segments and the application reads slowly. rwnd falls to 0 and the sender stalls. A window update lets it resume. Nothing is lost."

Then open `results/cwnd_vs_time.png`:

- "Here the network is the limit, with 10 segments per round trip. TCP grows until the router queue overflows. Three duplicate ACKs cause a fast retransmit. The timeout sets cwnd back to 1."

## 5. Dashboard and conclusion (Abdul Moiz)

In the browser, open **Compare protocols**, then change **Packet loss %**.

- "All nine protocols run on the same settings. Grey bars are transfers with missing or wrong data."
- "No protocol is best everywhere. Selective Repeat is best for lost data, cumulative ACKs help with lost ACKs, and TCP is best when the receiver or the network is the limit."

## Viva questions

1. **Why does UDP exist if it loses data?** It has no handshake, no waiting and a small header. For voice or DNS, speed matters more than repairing a loss.
2. **What can the checksum not detect?** Errors that cancel out, for example +1 in one 16-bit word and -1 in another. `--demo checksum` shows it.
3. **What is the flaw in RDT 2.0?** If the ACK is damaged the sender must resend, and the receiver cannot recognise the duplicate.
4. **Why are two sequence numbers enough for RDT 3.0?** Only one packet is in flight, so the receiver only has to tell a new packet from a copy of the last one.
5. **How does RDT 2.2 work without NAK?** It repeats the ACK of the last good packet. The sender treats this duplicate ACK like a NAK.
6. **Why is stop-and-wait slow?** It sends for 8.2 ms and then waits 100 ms, so it uses about 7.5% of the link.
7. **Why must the Selective Repeat window be at most half the sequence space?** Otherwise, after lost ACKs, an old packet could carry a number that the receiver expects from a new one.
8. **When is Go-Back-N better than Selective Repeat?** When ACKs are lost. A later cumulative ACK also confirms the earlier packets. In scenario C it was more than twice as fast.
9. **What is the difference between flow control and congestion control?** Flow control (rwnd) protects the receiver. Congestion control (cwnd) protects the network. The sender uses the smaller of the two.
10. **Why is it called slow start if it is exponential?** It starts slowly, with one segment, and then doubles every round trip.
11. **What happens on three duplicate ACKs, and on a timeout?** Three duplicates mean later packets still arrive, so cwnd is roughly halved. A timeout suggests heavier congestion, so cwnd falls to 1 MSS.
12. **What if the window update after rwnd = 0 is lost?** Both sides would wait forever. A persist timer sends probes that force the receiver to report its window again.
13. **How does TCP separate two clients on port 80?** By source IP, source port, destination IP and destination port. UDP looks only at the destination port.
14. **Why does TCP slow down in scenario B although nothing is congested?** It takes every loss as a sign of congestion. It cannot tell random loss from a full queue.
15. **How do you know the results are correct?** Each run compares received and sent data byte for byte, the tests cover every protocol under loss, corruption and ACK loss, and a fixed seed repeats any run exactly.

"""TCP: handshake, byte numbering, flow control, congestion control, teardown."""
import unittest

from tlsim import SimConfig, simulate
from tlsim.segment import ACK, FIN, SYN


def run(**kw):
    return simulate("tcp", SimConfig(**kw))


class ConnectionTests(unittest.TestCase):
    def test_three_way_handshake_numbers(self):
        h = {title: seg for _, title, seg in run().headers}
        syn, synack, ack = h["SYN"], h["SYN+ACK"], h["ACK (handshake)"]
        self.assertEqual(syn.flags, SYN)
        self.assertEqual(synack.flags, SYN | ACK)
        self.assertEqual(synack.ack, syn.seq + 1)
        self.assertEqual((ack.seq, ack.ack), (syn.seq + 1, synack.seq + 1))

    def test_byte_based_numbers(self):
        h = {title: seg for _, title, seg in run(mss=700).headers}
        self.assertEqual(h["First data segment"].seq, h["SYN"].seq + 1)
        self.assertEqual(h["First data ACK"].ack, h["SYN"].seq + 1 + 700)

    def test_teardown_closes_both_sides(self):
        for seed in range(10):
            r = run(loss=0.15, ack_loss=0.15, seed=seed)
            infos = [x.info for x in r.rows]
            self.assertIn("TIME_WAIT over -> CLOSED", infos)
            self.assertIn("last ACK, connection closed", infos)

    def test_fin_consumes_one_number(self):
        h = {title: seg for _, title, seg in run().headers}
        self.assertTrue(h["FIN+ACK"].has(FIN))
        self.assertEqual(h["FIN+ACK"].seq, h["SYN"].seq + 1 + 20000)


class ReliabilityTests(unittest.TestCase):
    def test_exact_delivery(self):
        for seed in range(15):
            with self.subTest(seed=seed):
                self.assertTrue(run(loss=0.2, corrupt=0.1, ack_loss=0.2, seed=seed).metrics.intact)

    def test_exact_delivery_small_buffer_and_loss(self):
        for seed in range(10):
            with self.subTest(seed=seed):
                r = run(loss=0.1, ack_loss=0.2, rcv_buffer=3000, read_rate=10, capacity=4, seed=seed)
                self.assertTrue(r.metrics.intact)


class FlowControlTests(unittest.TestCase):
    def test_sender_stalls_and_resumes(self):
        r = run(rcv_buffer=3000, read_rate=5)
        events = [w.event for w in r.windows]
        self.assertIn("stall", events)
        self.assertIn("resume", events)
        self.assertTrue(r.metrics.intact)

    def test_no_receiver_overflow_and_window_respected(self):
        r = run(rcv_buffer=4000, read_rate=10, size=40000)
        self.assertEqual(r.metrics.buffer_drops, 0)
        self.assertTrue(all(w.in_flight <= 4000 for w in r.windows))

    def test_no_stall_with_fast_reader(self):
        self.assertNotIn("stall", [w.event for w in run().windows])


class CongestionControlTests(unittest.TestCase):
    def test_slow_start_doubles_every_rtt(self):
        r = run(size=60000, ssthresh=64, bandwidth=1000)
        # The handshake takes one RTT (100 ms). Then cwnd is 2^k MSS after k rounds.
        after_round = [max(w.cwnd for w in r.windows if w.time < 100 * (k + 1) + 50) / 1000 for k in range(0, 4)]
        self.assertEqual(after_round, [1, 2, 4, 8])

    def test_congestion_avoidance_is_linear(self):
        r = run(size=200000, ssthresh=4, bandwidth=1000)
        rounds = [max(w.cwnd for w in r.windows if w.time < 100 * (k + 1) + 50) / 1000 for k in range(5, 10)]
        for a, b in zip(rounds, rounds[1:]):
            self.assertTrue(0.7 < b - a <= 1.0, rounds)

    def test_timeout_sets_cwnd_to_one_mss(self):
        r = run(loss=0.3, size=40000, seed=3)
        cwnds = [w.cwnd for w in r.windows if w.event == "timeout"]
        self.assertTrue(cwnds)
        self.assertTrue(all(c == 1000 for c in cwnds))

    def test_timeout_during_fast_recovery_keeps_ssthresh(self):
        # The same loss must not change ssthresh twice (RFC 5681).
        r = run(size=150000, capacity=12, ssthresh=16, loss=0.02, seed=9)
        events = [w for w in r.windows if w.event]
        i = [w.event for w in events].index("timeout")
        self.assertEqual(events[i - 1].event, "fast retransmit")
        self.assertEqual(events[i].ssthresh, events[i - 1].ssthresh)

    def test_three_duplicate_acks_trigger_fast_retransmit(self):
        r = run(capacity=10, size=100000, ssthresh=64)
        self.assertIn("fast retransmit", [w.event for w in r.windows])

    def test_loss_only_when_capacity_is_exceeded(self):
        self.assertEqual(run(size=100000, capacity=0).metrics.overflow, 0)
        self.assertGreater(run(size=100000, capacity=5, ssthresh=64).metrics.overflow, 0)

    def test_effective_window_is_minimum(self):
        for w in run(size=100000, capacity=8, rcv_buffer=6000, read_rate=30).windows:
            if not w.event:
                self.assertLessEqual(w.in_flight, 6000)


if __name__ == "__main__":
    unittest.main()

"""RDT 1.0 to 3.0, Go-Back-N and Selective Repeat."""
import unittest

from tlsim import SimConfig, simulate

HARSH = dict(loss=0.2, corrupt=0.1, ack_loss=0.2)


class RDTTests(unittest.TestCase):
    def test_rdt10_perfect_and_corrupt(self):
        self.assertTrue(simulate("rdt1.0", SimConfig()).metrics.intact)
        self.assertFalse(simulate("rdt1.0", SimConfig(corrupt=0.5)).metrics.intact)

    def test_rdt20_nak_repairs_corrupted_data(self):
        r = simulate("rdt2.0", SimConfig(corrupt=0.3, ack_corrupt=0))
        self.assertTrue(r.metrics.intact)
        self.assertEqual(r.log.count("NAK"), r.metrics.retransmissions)
        self.assertGreater(r.metrics.retransmissions, 0)

    def test_rdt20_flaw_corrupted_ack_duplicates_data(self):
        r = simulate("rdt2.0", SimConfig(corrupt=0, ack_corrupt=0.3))
        self.assertFalse(r.metrics.intact)
        self.assertGreater(len(r.received), len(r.sent))
        self.assertTrue(any("FLAW" in n for n in r.notes))

    def test_rdt21_and_22_survive_corrupted_acks(self):
        for p in ("rdt2.1", "rdt2.2"):
            for seed in range(10):
                with self.subTest(p=p, seed=seed):
                    self.assertTrue(simulate(p, SimConfig(corrupt=0.3, seed=seed)).metrics.intact)

    def test_rdt22_never_sends_nak(self):
        self.assertEqual(simulate("rdt2.2", SimConfig(corrupt=0.4)).log.count("NAK"), 0)

    def test_rdt2x_stalls_on_loss_but_rdt30_does_not(self):
        for p in ("rdt2.0", "rdt2.1", "rdt2.2"):
            r = simulate(p, SimConfig(loss=0.3))
            self.assertFalse(r.metrics.intact)
            self.assertTrue(any("STALLED" in n for n in r.notes))
        self.assertTrue(simulate("rdt3.0", SimConfig(loss=0.3)).metrics.intact)

    def test_rdt30_premature_timeout_is_harmless(self):
        r = simulate("rdt3.0", SimConfig(timeout=60))
        self.assertTrue(r.metrics.intact)
        self.assertGreater(r.metrics.retransmissions, 0)


class PipelineTests(unittest.TestCase):
    def test_exact_delivery_under_harsh_conditions(self):
        for p in ("rdt3.0", "gbn", "sr"):
            for window in (1, 4, 8):
                for seed in range(8):
                    with self.subTest(p=p, window=window, seed=seed):
                        r = simulate(p, SimConfig(window=window, seed=seed, **HARSH))
                        self.assertTrue(r.metrics.intact)

    def test_exact_delivery_with_reordering(self):
        for p in ("gbn", "sr", "tcp"):
            for seed in range(8):
                r = simulate(p, SimConfig(loss=0.1, reorder=0.3, jitter=20, seed=seed))
                self.assertTrue(r.metrics.intact, (p, seed))

    def test_pipelining_is_faster_than_stop_and_wait(self):
        t = {p: simulate(p, SimConfig()).metrics.completion_ms for p in ("rdt3.0", "gbn", "sr")}
        self.assertLess(t["gbn"] * 3, t["rdt3.0"])
        self.assertAlmostEqual(t["gbn"], t["sr"])

    def test_gbn_resends_window_sr_resends_one(self):
        cfg = dict(loss=0.1, window=8, size=40000)
        gbn = sum(simulate("gbn", SimConfig(seed=s, **cfg)).metrics.retransmissions for s in range(5))
        sr = sum(simulate("sr", SimConfig(seed=s, **cfg)).metrics.retransmissions for s in range(5))
        self.assertGreater(gbn, 2 * sr)

    def test_gbn_never_buffers_sr_does(self):
        cfg = dict(loss=0.2, window=4)
        self.assertEqual(simulate("gbn", SimConfig(**cfg)).log.count("BUFFER"), 0)
        self.assertGreater(simulate("sr", SimConfig(**cfg)).log.count("BUFFER"), 0)

    def test_gbn_cumulative_ack_covers_lost_acks(self):
        m = simulate("gbn", SimConfig(ack_loss=0.3, window=4, size=40000)).metrics
        lost_acks = 0.3 * 40
        self.assertTrue(m.intact)
        self.assertLess(m.retransmissions, lost_acks)

    def test_window_is_never_exceeded(self):
        for p in ("gbn", "sr"):
            r = simulate(p, SimConfig(window=4, **HARSH))
            for row in r.rows:
                if row.node == "SENDER" and "next=" in row.window:
                    base = int(row.window[1:].split("..")[0])
                    self.assertLessEqual(int(row.window.split("next=")[1]) - base, 4)


if __name__ == "__main__":
    unittest.main()

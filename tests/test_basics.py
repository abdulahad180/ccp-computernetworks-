"""Checksum, segmentation, reassembly, demultiplexing, UDP, configuration."""
import random
import unittest

from tlsim import ConfigError, SimConfig, checksum, mux, simulate
from tlsim.segment import Segment, reassemble, segment_message


class ChecksumTests(unittest.TestCase):
    def test_known_rfc1071_example(self):
        data = bytes.fromhex("0001f203f4f5f6f7")
        self.assertEqual(checksum.ones_complement_sum(data), 0xDDF2)
        self.assertEqual(checksum.compute(data), 0x220D)

    def test_clean_segment_passes(self):
        self.assertTrue(Segment(1, 2, payload=b"odd").seal().is_valid())

    def test_every_single_bit_flip_is_detected(self):
        data = b"transport layer"
        c = checksum.compute(data)
        for bit in range(len(data) * 8):
            bad = bytearray(data)
            bad[bit // 8] ^= 1 << (bit % 8)
            self.assertFalse(checksum.verify(bytes(bad), c))

    def test_offsetting_errors_are_not_detected(self):
        c = checksum.compute(b"\x00\x05\x00\x05")
        self.assertTrue(checksum.verify(b"\x00\x06\x00\x04", c))

    def test_header_fields_are_covered(self):
        seg = Segment(1, 2, seq=7, ack=9).seal()
        seg.ack = 10
        self.assertFalse(seg.is_valid())


class SegmentationTests(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual([len(c) for c in segment_message(b"x" * 2500, 1000)], [1000, 1000, 500])

    def test_reassembly_out_of_order_with_duplicates(self):
        data = random.Random(1).randbytes(5432)
        segs, seq = [], 100
        for c in segment_message(data, 500):
            segs.append(Segment(seq=seq, payload=c))
            seq += len(c)
        segs += segs[2:4]
        random.Random(2).shuffle(segs)
        self.assertEqual(reassemble(segs), data)

    def test_gap_is_reported(self):
        with self.assertRaises(ValueError):
            reassemble([Segment(seq=0, payload=b"ab"), Segment(seq=4, payload=b"ef")])


class DemuxTests(unittest.TestCase):
    def test_udp_shares_one_socket_tcp_separates(self):
        udp, tcp, _ = mux.run_demo()
        self.assertEqual(len({id(s) for _, _, s in udp}), 1)
        self.assertEqual(len({id(s) for _, _, s in tcp}), len(tcp))

    def test_same_source_port_different_ip(self):
        _, tcp, _ = mux.run_demo()
        self.assertEqual(tcp[0][1].src_port, tcp[1][1].src_port)
        self.assertIsNot(tcp[0][2], tcp[1][2])

    def test_unknown_port_and_missing_syn(self):
        host = mux.Demultiplexer("10.0.0.9")
        host.listen_tcp(80, lambda s: mux.Socket("x"))
        self.assertIsNone(host.receive(Segment(1, 99, dst_ip="10.0.0.9", proto="UDP")))
        self.assertIsNone(host.receive(Segment(1, 80, dst_ip="10.0.0.9")))


class UDPTests(unittest.TestCase):
    def test_perfect_channel(self):
        r = simulate("udp", SimConfig())
        self.assertTrue(r.metrics.intact)
        self.assertEqual(r.metrics.control_sent, 0)

    def test_loss_is_not_repaired(self):
        m = simulate("udp", SimConfig(loss=0.3, size=50000)).metrics
        self.assertLess(m.delivery_ratio, 1)
        self.assertEqual(m.retransmissions, 0)

    def test_corrupted_datagram_is_dropped(self):
        m = simulate("udp", SimConfig(corrupt=1.0)).metrics
        self.assertEqual(m.segments_delivered, 0)


class ConfigTests(unittest.TestCase):
    def test_bad_values_are_rejected(self):
        for bad in (dict(size=0), dict(loss=1.5), dict(rcv_buffer=10), dict(dst_port=70000)):
            with self.assertRaises(ConfigError):
                SimConfig(**bad)

    def test_window_limits(self):
        with self.assertRaises(ConfigError):
            simulate("sr", SimConfig(window=5, seq_space=8))
        with self.assertRaises(ConfigError):
            simulate("gbn", SimConfig(window=8, seq_space=8))

    def test_seed_reproduces_run(self):
        a, b = (simulate("sr", SimConfig(loss=0.2, seed=5)).rows for _ in range(2))
        self.assertEqual(a, b)
        self.assertNotEqual(a, simulate("sr", SimConfig(loss=0.2, seed=6)).rows)


if __name__ == "__main__":
    unittest.main()

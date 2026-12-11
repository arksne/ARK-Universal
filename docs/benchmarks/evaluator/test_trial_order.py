"""Synthetic seeds only. No study assignments are made by these tests."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from export_participant_packet import PROTOCOL, PROMPT_SHA256, packet_bytes
from prepare_trial_order import write_schedule


class TrialOrderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.seed = root / "seed.txt"
        self.out = root / "order.json"
        self.seed.write_bytes(b"0123456789abcdef" * 2)

    def test_versioned_order_and_private_receipt(self):
        write_schedule(self.seed, self.out)
        raw = self.out.read_bytes()
        data = json.loads(raw)
        self.assertEqual(set(data), {"schema", "status", "seed", "prompt_sha256", "order"})
        self.assertEqual(data["schema"], "desk-organizer-v1/schedule-1")
        self.assertEqual(data["status"], "NOT_RUN")
        self.assertEqual(data["seed"], "0123456789abcdef" * 2)
        self.assertEqual(data["prompt_sha256"], hashlib.sha256(packet_bytes(PROTOCOL.read_bytes())).hexdigest())
        self.assertEqual(data["prompt_sha256"], PROMPT_SHA256)
        expected = [{"block": b, "position": i, "arm": arm}
                    for b, block in enumerate(("BDAC", "BACD", "BACD"), 1)
                    for i, arm in enumerate(block, 1)]
        self.assertEqual(data["order"], expected)
        for ending in (b"\n", b"\r\n"):
            self.seed.write_bytes(b"0123456789abcdef" * 2 + ending)
            other = self.out.with_suffix("." + str(len(ending)))
            write_schedule(self.seed, other)
            self.assertEqual(raw, other.read_bytes())

    def test_other_seed(self):
        self.seed.write_bytes(b"00" * 16)
        write_schedule(self.seed, self.out)
        rows = json.loads(self.out.read_bytes())["order"]
        self.assertEqual("".join(r["arm"] for r in rows), "ADCBBDACDCAB")

    def test_reject_bad_seed_or_prompt_before_creating_output(self):
        for value in (b"", b"A" * 32, b"0" * 31, b"0" * 33, b"0" * 32 + b"\n\n", b"0" * 32 + b" "):
            with self.subTest(value=value):
                self.seed.write_bytes(value)
                with self.assertRaises(ValueError):
                    write_schedule(self.seed, self.out)
                self.assertFalse(self.out.exists())
        self.seed.write_bytes(b"0" * 32)
        altered = self.out.with_suffix(".md")
        altered.write_bytes(PROTOCOL.read_bytes().replace(b"asymmetric", b"symmetric", 1))
        with self.assertRaises(ValueError):
            write_schedule(self.seed, self.out, altered)
        self.assertFalse(self.out.exists())

    def test_refuses_overwrite(self):
        self.out.write_bytes(b"previous run card")
        with self.assertRaises(FileExistsError):
            write_schedule(self.seed, self.out)
        self.assertEqual(self.out.read_bytes(), b"previous run card")

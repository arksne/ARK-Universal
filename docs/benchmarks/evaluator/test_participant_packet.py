"""No participant code is executed; only the exported input bytes are tested."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import export_participant_packet as exporter


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.source = exporter.PROTOCOL.read_bytes().replace(b"\r\n", b"\n")

    def test_frozen_bytes_and_crlf(self):
        expected = "8b3839d6a3f09384795ae61486ca118801a534aac98c508f7330e586033dd7bb"
        for sep in (b"\n", b"\r\n"):
            packet = exporter.packet_bytes(self.source.replace(b"\n", sep))
            self.assertEqual(len(packet), 973)
            self.assertEqual(hashlib.sha256(packet).hexdigest(), expected)
            self.assertIn("160 × 90 × 10", packet.decode("utf-8"))
            self.assertTrue(packet.endswith(b"props.\n"))

    def test_operator_prose_never_exported(self):
        changed = self.source.replace(b"Give each fresh session", b"OPERATOR-ONLY Give each fresh session")
        self.assertEqual(exporter.packet_bytes(changed + b"\nOPERATOR-ONLY\n"), exporter.packet_bytes(self.source))

    def test_reject_changed_or_ambiguous_packet_before_creating_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dest = Path(tmp) / "protocol.md", Path(tmp) / "packet.txt"
            for before, after in ((b"matte teal", b"matte blue"), (b"matte teal", b"matte  teal"),
                                  (b"```text\n", b"```text\r"), (b"props.\n```", b"props.\n"),
                                  (b"```text\n", b"```text\n```text\n"),
                                  (exporter.START, exporter.START + b"\n" + exporter.START),
                                  (exporter.END, b"## Replaced heading")):
                with self.subTest(before=before, after=after):
                    src.write_bytes(self.source.replace(before, after))
                    with self.assertRaises(ValueError):
                        exporter.export_packet(src, dest)
                    self.assertFalse(dest.exists())

    def test_cli_binary_write_and_refusal_to_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "packet.txt"
            cmd = [sys.executable, "-B", exporter.__file__, str(dest)]
            first = subprocess.run(cmd, capture_output=True, check=True)
            self.assertEqual(first.stdout, b"")
            self.assertEqual(dest.read_bytes(), exporter.packet_bytes(self.source))
            dest.write_bytes(b"keep existing input")
            second = subprocess.run(cmd, capture_output=True)
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(second.stdout, b"")
            self.assertEqual(dest.read_bytes(), b"keep existing input")

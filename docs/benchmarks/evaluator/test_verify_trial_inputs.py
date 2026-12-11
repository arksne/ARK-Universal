"""Only synthetic staging files; no participant or model is invoked."""
import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, mock_open, patch

from export_participant_packet import PROTOCOL, export_packet
from prepare_trial_order import write_schedule
import verify_trial_inputs as verifier


class PreflightTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.seed = self.root / "private-seed.txt"
        self.packet = self.root / "participant.txt"
        self.order = self.root / "private-order.json"
        self.args = [str(path) for path in (self.seed, self.packet, self.order)]
        self.seed.write_bytes(b"0123456789abcdef" * 2 + b"\r\n")
        export_packet(PROTOCOL, self.packet)
        write_schedule(self.seed, self.order)

    def assert_invalid(self, args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = verifier.main(args)
        self.assertEqual((code, stdout.getvalue(), stderr.getvalue()), (1, "INVALID NOT_RUN\n", ""))

    def test_cli_fixed_output_and_no_staging_writes(self):
        # Pin the pre-refactor writer's exact bytes independently of the reader.
        self.assertEqual(hashlib.sha256(self.order.read_bytes()).hexdigest(),
                         "709ab1136dfe84343bfc1c4647d95ea3867992d2ce2bb71128fc6c7c60735f78")
        cmd = [sys.executable, "-B", verifier.__file__, *self.args]
        for seed, expected in ((self.seed.read_bytes(), (0, "MATCH NOT_RUN\n", "")),
                               (b"0" * 32, (1, "INVALID NOT_RUN\n", ""))):
            self.seed.write_bytes(seed)
            before = {p: p.read_bytes() for p in self.root.iterdir()}
            run = subprocess.run(cmd, capture_output=True, text=True, cwd=self.root)
            self.assertEqual((run.returncode, run.stdout, run.stderr), expected)
            self.assertEqual({p: p.read_bytes() for p in self.root.iterdir()}, before)

    def test_reject_another_internally_valid_schedule(self):
        other = self.root / "other-seed"
        other.write_bytes(b"0" * 32)
        replacement = self.root / "other-order"
        write_schedule(other, replacement)
        self.order.write_bytes(replacement.read_bytes())
        self.assert_invalid(self.args)

    def test_reject_shuffled_rows_even_with_correct_seed_and_hash(self):
        card = json.loads(self.order.read_bytes())
        first, second = card["order"][:2]
        first["arm"], second["arm"] = second["arm"], first["arm"]
        self.order.write_bytes((json.dumps(card, indent=2) + "\n").encode())
        self.assert_invalid(self.args)

    def test_staged_bytes_are_not_normalized_or_repaired(self):
        for path in (self.packet, self.order):
            original = path.read_bytes()
            for changed in (original[:-1], original + b" ", original.replace(b"\n", b"\r\n"),
                            b"!" + original[1:], b"\xffprivate-data"):
                with self.subTest(file=path.name, size=len(changed)):
                    path.write_bytes(changed)
                    self.assert_invalid(self.args)
                    self.assertEqual(path.read_bytes(), changed)
            path.write_bytes(original)

    def test_missing_files_bad_seed_and_wrong_arguments_fail_quietly(self):
        for i in range(3):
            args = self.args.copy()
            args[i] = str(self.root / "missing-private-file")
            self.assert_invalid(args)
        self.assert_invalid(self.args[:-1])
        self.assert_invalid(self.args + ["--private-option"])
        self.seed.write_bytes(b"not-a-seed")
        self.assert_invalid(self.args)

    def test_reject_altered_or_oversized_protocol(self):
        copy = self.root / "protocol.md"
        source = PROTOCOL.read_bytes()
        with patch.object(verifier, "PROTOCOL", copy):
            for changed in (source.replace(b"matte teal", b"matte blue"),
                            source + b"x" * verifier.MAX_PROTOCOL_BYTES):
                copy.write_bytes(changed)
                self.assert_invalid(self.args)

    def test_reads_stop_after_one_extra_byte(self):
        packet, order = Mock(), Mock()
        for staged, source in ((packet, self.packet), (order, self.order)):
            staged.open = mock_open(read_data=source.read_bytes())
        self.assertTrue(verifier.verify_inputs(self.seed, packet, order))
        packet.open.return_value.read.assert_called_once_with(974)
        order.open.return_value.read.assert_called_once_with(1049)

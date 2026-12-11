"""Prepare the private desk-organizer-v1 trial order; never start a trial."""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path

from export_participant_packet import PROTOCOL, packet_bytes

SCHEMA = "desk-organizer-v1/schedule-1"


def write_schedule(seed_file, destination, protocol=PROTOCOL):
    with seed_file.open("rb") as stream:
        match = re.fullmatch(rb"([0-9a-f]{32})(?:\r?\n)?", stream.read(35))
    if match is None:
        raise ValueError("expected one lowercase 32-hex-digit seed")
    seed = match[1].decode("ascii")
    prompt_hash = hashlib.sha256(packet_bytes(protocol.read_bytes())).hexdigest()

    order = []
    for block in range(1, 4):
        def rank(arm):
            key = f"{SCHEMA}:{seed}:{block}:{arm}".encode("ascii")
            return hashlib.sha256(key).digest(), arm

        for position, arm in enumerate(sorted("ABCD", key=rank), 1):
            order.append({"block": block, "position": position, "arm": arm})

    card = {"schema": SCHEMA, "status": "NOT_RUN", "seed": seed,
            "prompt_sha256": prompt_hash, "order": order}
    payload = (json.dumps(card, indent=2) + "\n").encode("utf-8")
    # Restrict POSIX mode at creation; Windows confidentiality requires a private directory.
    with open(destination, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
        output.write(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed_file", type=Path, help="private file containing the operator's seed")
    parser.add_argument("output", type=Path, help="new schedule file inside an operator-only directory")
    args = parser.parse_args()
    try:
        write_schedule(args.seed_file, args.output)
    except (OSError, ValueError):
        parser.exit(1, "Schedule not created. Check seed, protocol and new output path.\n")

"""Operator only: compare staged inputs without starting a trial."""
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from export_participant_packet import PROTOCOL, packet_bytes
from prepare_trial_order import read_seed, schedule_bytes

MAX_PROTOCOL_BYTES = 64 * 1024


def _matches(path, expected):
    # Read one extra byte so a correct prefix with trailing data fails.
    with path.open("rb") as stream:
        return stream.read(len(expected) + 1) == expected


def verify_inputs(seed_file, packet_file, order_file):
    """Check bytes as read; the staged order is never parsed or trusted."""
    try:
        with PROTOCOL.open("rb") as stream:
            document = stream.read(MAX_PROTOCOL_BYTES + 1)
        if len(document) > MAX_PROTOCOL_BYTES:
            return False
        packet = packet_bytes(document)
        order = schedule_bytes(read_seed(seed_file), packet)
        return _matches(packet_file, packet) and _matches(order_file, order)
    except (OSError, ValueError):
        return False


def main(args):
    # Never echo private paths, arguments, contents or exception messages.
    if len(args) == 3 and verify_inputs(*map(Path, args)):
        print("MATCH NOT_RUN")
        return 0
    print("INVALID NOT_RUN")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

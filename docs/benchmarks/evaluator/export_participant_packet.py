"""Export the pinned desk-organizer-v1 brief, not the operator protocol."""
import argparse
import hashlib
from pathlib import Path

PROTOCOL = Path(__file__).resolve().parents[1] / "desk-organizer-v1.md"
START = b"## Participant packet"
END = b"## Freeze before spending trial budget"
PROMPT_SHA256 = "8b3839d6a3f09384795ae61486ca118801a534aac98c508f7330e586033dd7bb"


def packet_bytes(document):
    """Accept the versioned section layout and LF/CRLF, never other content."""
    document = document.replace(b"\r\n", b"\n")
    if b"\r" in document:
        raise ValueError("unexpected line ending")
    lines = document.split(b"\n")
    if lines.count(START) != 1 or lines.count(END) != 1:
        raise ValueError("missing or ambiguous packet section")
    section = lines[lines.index(START) + 1:lines.index(END)]
    fences = [(i, line) for i, line in enumerate(section)
              if line.lstrip().startswith((b"```", b"~~~"))]
    if (any(line.lstrip().startswith(b"## ") for line in section)
            or [line for _, line in fences] != [b"```text", b"```"]):
        raise ValueError("unexpected packet boundaries")
    payload = b"\n".join(section[fences[0][0] + 1:fences[1][0]]) + b"\n"
    if hashlib.sha256(payload).hexdigest() != PROMPT_SHA256:
        raise ValueError("frozen prompt digest mismatch")
    return payload


def export_packet(source, destination):
    payload = packet_bytes(source.read_bytes())
    with destination.open("xb") as output:
        output.write(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new participant input file (never overwritten)")
    args = parser.parse_args()
    try:
        export_packet(PROTOCOL, args.output)
    except (ValueError, OSError):
        parser.exit(1, "Packet not exported. Check the frozen protocol and use a new writable path.\n")

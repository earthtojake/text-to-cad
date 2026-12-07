"""What a page reads of an ``.xbf``, made of the file's own bytes in a process of its own: for a server that keeps a
page's pieces of the documents it builds, which runs this after a build (``giving.page_pieces``).

    python -P -m cad._internal.pieces [--held FILE] [--most BYTES] XBF OUTDIR

The file's version is the SHA-256 of its bytes, as a server of files names it. The index's first line names the
meshes' maker (``{"mesher"}``, ``kept.mesher_folder("native")``: what decides their bytes). Each piece is written in
OUTDIR as ``<n>.gz``, one gzip member a piece that joins others (``joinable``), and said, once it is written, by a
line of ``OUTDIR/index.jsonl``: ``{"kind", "id", "file", "bytes", "sha256"}`` (the bytes and digest the piece's
own), or, for a mesh named in ``--held`` (a JSON list of ids), ``{"kind", "id", "held": true}``, made by none. The
last line is ``{"complete": true}``, or ``{"complete": false, "over": true}`` where the members came to more than
``--most`` bytes, and nothing more is made: a process stopped meanwhile leaves what it said. The process is made one
no other of its user's may attach to or read the memory of (``PR_SET_DUMPABLE``): what a build's script left running
is no author of what it says.
"""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

# The gzip header of a member (RFC 1952): no name, no time, no flags, its system unknown.
HEADER = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff"
# The end of a member's deflate stream before its trailer: its data flushed to a byte boundary (an empty stored
# block), then an empty last block. Cut there, members are joined into one stream (``joinable``).
JOINED_END = b"\x00\x00\xff\xff\x03\x00"


def joinable(data: bytes, level: int = 6) -> bytes:
    """``data`` as one gzip member whose deflate stream ends ``JOINED_END``: without its header, those two last
    bytes and its trailer, it is blocks that end on a byte, which the next member's blocks follow in one deflate
    stream, so a server sends many pieces as one gzip stream, compressed once, its CRC-32 that of each member's
    trailer combined."""
    deflate = zlib.compressobj(level, zlib.DEFLATED, -15)
    body = deflate.compress(data) + deflate.flush(zlib.Z_SYNC_FLUSH) + deflate.flush(zlib.Z_FINISH)
    assert body.endswith(JOINED_END), body[-8:]
    return HEADER + body + struct.pack("<II", zlib.crc32(data), len(data) & 0xFFFFFFFF)


def undumpable() -> None:
    """This process made one no other of its user's may trace or read (Linux's ``PR_SET_DUMPABLE`` 0)."""
    if not sys.platform.startswith("linux"):
        return
    import ctypes

    try:
        ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0)
    except (OSError, AttributeError):
        pass


def collect(xbf: Path, out: Path, held: frozenset[str], most: int) -> bool:
    """Each piece of ``xbf`` written in ``out`` and said in its index, as the module says; whether all of them were."""
    from cad._engine.giving import page_pieces
    from cad._engine.render.kept import mesher_folder

    version = hashlib.sha256(xbf.read_bytes()).hexdigest()
    out.mkdir(parents=True, exist_ok=True)
    written = 0
    with open(out / "index.jsonl", "w", encoding="utf-8") as index:
        def say(line: dict) -> None:
            index.write(json.dumps(line) + "\n")
            index.flush()

        say({"mesher": mesher_folder("native")})
        for number, (kind, ident, data) in enumerate(page_pieces(xbf, version, held)):
            if data is None:
                say({"kind": kind, "id": ident, "held": True})
                continue
            member = joinable(data)
            written += len(member)
            if most and written > most:
                say({"complete": False, "over": True})
                return False
            name = f"{number}.gz"
            (out / name).write_bytes(member)
            say({"kind": kind, "id": ident, "file": name, "bytes": len(data),
                 "sha256": hashlib.sha256(data).hexdigest()})
        say({"complete": True})
    return True


def main(argv: list[str] | None = None) -> int:
    from cad._cli.parser import parser as command_parser

    parser = command_parser("python -m cad._internal.pieces", description=__doc__.split("\n\n")[0])
    parser.add_argument("xbf", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--held", type=Path, help="a JSON list of the meshes' ids not to make")
    parser.add_argument("--most", type=int, default=0, help="the most bytes the members come to (0: no most)")
    args = parser.parse_args(argv)
    undumpable()
    held = frozenset(str(ident) for ident in json.loads(args.held.read_text(encoding="utf-8"))) if args.held else frozenset()
    return 0 if collect(args.xbf, args.out, held, args.most) else 3


if __name__ == "__main__":
    sys.exit(main())

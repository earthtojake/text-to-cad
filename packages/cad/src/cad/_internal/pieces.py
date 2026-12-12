"""What a page reads of an ``.xbf``, made of the file's own bytes in a process of its own: for a server that keeps the
artifacts the viewer needs to draw the documents it builds, which runs this after a build (``giving.page_pieces``).

    python -I -m cad._internal.pieces [--most BYTES] NAME < HELD_LINE_THEN_XBF > STREAM

Its input is one line, a JSON list of the meshes' ids not to make (held), then the file's bytes, named ``NAME`` (its
stem is the name the structure is read under). Nothing is read or written by path: what it says goes to its output,
each line a JSON object. The file's version is the SHA-256 of its bytes, as a server of files names it. The first
line names what its meshes and its structure are kept by (``{"mesher", "structurer"}``: ``kept.reader_folder`` of
``stills._reader`` and of ``stills._structurer``, which in a wheel are ``kept.mesher_folder("native")`` and
``kept.structurer_folder()``, what decides their bytes, and in a checkout its own library's, which no image names).
Each piece is then ``{"kind", "id", "bytes", "sha256", "stored"}`` (the bytes and digest the piece's
own) followed by its ``stored`` bytes, one gzip member that joins others (``joinable``); or, for a mesh named held,
``{"kind", "id", "held": true}``, made by none. The last line is ``{"complete": true}``, or ``{"complete": false,
"over": true}`` where the members came to more than ``--most`` bytes, and nothing more is made: a process stopped
meanwhile leaves what it said.

What it makes is the account's claim about its own file, as the file is: a server checks each piece as it reads it
and keeps it for that account alone.
"""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import zlib
from typing import BinaryIO

# The gzip header of a member (RFC 1952): no name, no time, no flags, its system unknown.
HEADER = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff"
# The end of a member's deflate stream before its trailer: its data flushed to a byte boundary (an empty stored
# block), then an empty last block. Cut there, members are joined into one stream (``joinable``).
JOINED_END = b"\x00\x00\xff\xff\x03\x00"
# The longest line of held ids it reads.
HELD_BYTES = 64 * 1024 * 1024


def joinable(data: bytes, level: int = 6) -> bytes:
    """``data`` as one gzip member whose deflate stream ends ``JOINED_END``: without its header, those two last
    bytes and its trailer, it is blocks that end on a byte, which the next member's blocks follow in one deflate
    stream, so a server sends many pieces as one gzip stream, compressed once, its CRC-32 that of each member's
    trailer combined."""
    deflate = zlib.compressobj(level, zlib.DEFLATED, -15)
    body = deflate.compress(data) + deflate.flush(zlib.Z_SYNC_FLUSH) + deflate.flush(zlib.Z_FINISH)
    assert body.endswith(JOINED_END), body[-8:]
    return HEADER + body + struct.pack("<II", zlib.crc32(data), len(data) & 0xFFFFFFFF)


def makers() -> dict[str, str]:
    """What the meshes and the structure this process makes are kept by, by what decides their bytes: a wheel's
    ``mesher_folder("native")`` and ``structurer_folder()``; a checkout's own, named by its library's build besides,
    which no server's image names, so none of its pieces is answered as the wheel's."""
    from cad._engine.render.kept import reader_folder
    from cad._engine.render.stills import _reader, _structurer

    return {"mesher": reader_folder(_reader()), "structurer": reader_folder(_structurer())}


def collect(name: str, data: bytes, held: frozenset[str], most: int, out: BinaryIO) -> bool:
    """Each piece of ``data``, the ``.xbf`` named ``name``, said on ``out`` with its member, as the module says;
    whether all of them were."""
    from cad._engine.giving import page_pieces

    version = hashlib.sha256(data).hexdigest()
    written = 0

    def say(line: dict, member: bytes = b"") -> None:
        out.write(json.dumps(line).encode("utf-8") + b"\n" + member)
        out.flush()

    say(makers())
    for kind, ident, piece in page_pieces(name, version, held, data=data):
        if piece is None:
            say({"kind": kind, "id": ident, "held": True})
            continue
        member = joinable(piece)
        written += len(member)
        if most and written > most:
            say({"complete": False, "over": True})
            return False
        say({"kind": kind, "id": ident, "bytes": len(piece), "sha256": hashlib.sha256(piece).hexdigest(),
             "stored": len(member)}, member)
    say({"complete": True})
    return True


USAGE = "usage: python -m cad._internal.pieces [--most BYTES] NAME < HELD_LINE_THEN_XBF > STREAM"


def arguments(argv: list[str]) -> tuple[str, int]:
    """The file's name (its stem is the name its structure is read under) and ``--most``, the most bytes the members
    come to (0: no most). Read by hand: this module is the library's, which uses none of the command's parsers, and
    the one process that runs it names these two alone."""
    name: str | None = None
    most = 0
    rest = list(argv)
    while rest:
        word = rest.pop(0)
        if word in ("-h", "--help"):
            print(f"{USAGE}\n\n{(__doc__ or '').split(chr(10) + chr(10))[0]}")
            raise SystemExit(0)
        if word == "--most" and rest and rest[0].isdigit():
            most = int(rest.pop(0))
        elif word.startswith("--most=") and word[len("--most="):].isdigit():
            most = int(word[len("--most="):])
        elif name is None and not word.startswith("-"):
            name = word
        else:
            raise ValueError(f"unexpected argument {word!r}")
    if name is None:
        raise ValueError("the file's name is missing")
    return name, most


def main(argv: list[str] | None = None) -> int:
    try:
        name, most = arguments(sys.argv[1:] if argv is None else argv)
        source = sys.stdin.buffer
        held = frozenset(str(ident) for ident in json.loads(source.readline(HELD_BYTES) or b"[]"))
    except (ValueError, TypeError) as error:
        detail = "the input's first line is a JSON list of the held meshes' ids" \
            if isinstance(error, (json.JSONDecodeError, TypeError)) else str(error)
        print(f"{USAGE}\nerror: {detail}", file=sys.stderr)
        return 2
    return 0 if collect(name, source.read(), held, most, sys.stdout.buffer) else 3


if __name__ == "__main__":
    sys.exit(main())

"""A still's frame as PNG bytes (``encode``): the same bytes at any thread count."""

from __future__ import annotations

import os
import struct
import zlib

import numpy as np

__all__ = ["encode"]


#: The rows a PNG's data is deflated in, a piece at a time on threads (``encode``): this many bytes of rows a piece.
DEFLATE_PIECE = 1 << 20


def encode(frame: np.ndarray) -> bytes:
    """sRGB bytes (height, width, 3), or with alpha (4), as a PNG: eight-bit RGB or RGBA, rows
    unfiltered, deflated by zlib (fast on a frame of flat backdrop, and the smaller file). A large frame's rows are deflated in pieces of ``DEFLATE_PIECE`` bytes at once on threads, each
    flushed to a byte's edge and the pieces laid end to end as one stream (as pigz does): the same bytes however many
    threads there are."""
    height, width, channels = frame.shape
    rows = np.empty((height, 1 + width * channels), np.uint8)
    rows[:, 0] = 0  # each row's filter: none
    rows[:, 1:] = np.ascontiguousarray(frame, np.uint8).reshape(height, width * channels)

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    colour = 6 if channels == 4 else 2  # RGBA, else RGB
    return b"".join([b"\x89PNG\r\n\x1a\n", chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, colour, 0, 0, 0)),
                     chunk(b"IDAT", _deflate(memoryview(rows).cast("B"))), chunk(b"IEND", b"")])


def _deflate(data: memoryview) -> bytes:
    """``data`` as a zlib stream at level 6, in pieces on threads where it is more than one (``encode``)."""
    if len(data) <= DEFLATE_PIECE:
        return zlib.compress(data, 6)
    import concurrent.futures

    pieces = [data[at:at + DEFLATE_PIECE] for at in range(0, len(data), DEFLATE_PIECE)]

    def deflated(at: int) -> bytes:
        packer = zlib.compressobj(6, zlib.DEFLATED, -15)  # raw deflate: the stream's header and check are laid once
        body = packer.compress(pieces[at])
        return body + packer.flush(zlib.Z_FINISH if at == len(pieces) - 1 else zlib.Z_SYNC_FLUSH)

    with concurrent.futures.ThreadPoolExecutor(min(len(pieces), os.cpu_count() or 1)) as threads:
        bodies = list(threads.map(deflated, range(len(pieces))))
    return b"".join([b"\x78\x9c", *bodies, struct.pack(">I", zlib.adler32(data) & 0xFFFFFFFF)])

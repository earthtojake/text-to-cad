"""The thumbnails a printer's screen shows beside a G-code file (``cad.stl.thumbnails``, ``cad.threemf.thumbnails``).

A slicer run without its window (OrcaSlicer's command line) writes the printer profile's ``; thumbnails =
96x96/PNG, 300x300/PNG`` into the G-code and no picture of it, so the printer's file list shows a blank
preview. This draws the mesh the G-code was sliced from with the engine's snapshot, once at each size the
G-code's own ``; thumbnails =`` line asks for, encodes each as that line says (PNG, QOI or JPG), and writes
the blocks firmware reads (``; thumbnail begin WxH <length>`` with base64 lines of 78 characters, ``;
thumbnail_QOI begin`` and ``; thumbnail_JPG begin`` for the others) inside the ``THUMBNAIL_BLOCK`` wrapper
OrcaSlicer writes, after the header comment block and before the first G-code. Blocks already there are
replaced, so it is run again with no harm, and the file is rewritten whole beside itself and moved into place:
a failure leaves it as it was (the package's law 16). The G-code's text after its header is copied as it is.

The standard library and Pillow, which the package requires; the drawing is the engine's (``cad.engine.api``).
"""

from __future__ import annotations

import base64
import os
import re
import struct
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cad._internal.atomic_replace import replace_atomic
from cad._internal.refused import ArgumentRefused

__all__ = ["Block", "Thumbnailed", "encode_qoi", "parse_sizes", "thumbnails_for", "write_blocks"]

#: The formats a ``; thumbnails =`` entry names, and the tag each one's block is written under (the tag
#: PrusaSlicer, OrcaSlicer and the firmware that reads them use).
TAGS = {"PNG": "thumbnail", "QOI": "thumbnail_QOI", "JPG": "thumbnail_JPG"}
WRAP = 78  # base64 characters a line holds, as the slicers write them
_ENTRY = re.compile(r"^(\d+)x(\d+)(?:/([A-Za-z_]+))?$")


@dataclass(frozen=True)
class Block:
    """One thumbnail written: its size and format, and the base64 characters it takes."""

    width: int
    height: int
    format: str
    length: int


@dataclass(frozen=True)
class Thumbnailed:
    """What ``thumbnails`` did: the G-code it wrote into, each block it wrote, and how many it replaced."""

    gcode: Path
    blocks: tuple[Block, ...] = field(default_factory=tuple)
    replaced: int = 0

    def human_lines(self) -> list[str]:
        sizes = ", ".join(f"{block.width}x{block.height}/{block.format}" for block in self.blocks)
        replaced = f" (replacing {self.replaced})" if self.replaced else ""
        return [f"wrote {len(self.blocks)} thumbnails{replaced} into {self.gcode}: {sizes}"]


def parse_sizes(text: str, default_format: str = "PNG") -> list[tuple[int, int, str]]:
    """A ``; thumbnails =`` value (``96x96/PNG, 300x300/PNG``) as ``(width, height, format)``, in order. An entry
    with no format is ``default_format``'s (the older ``thumbnails =`` and ``thumbnails_format =`` pair). A format
    that is none of PNG, QOI and JPG (a printer's own, ``BTT_TFT``, ``ColPic``) is refused by name."""
    sizes: list[tuple[int, int, str]] = []
    for entry in (part.strip() for part in text.split(",")):
        if not entry:
            continue
        found = _ENTRY.match(entry)
        if found is None:
            raise ArgumentRefused(f"the G-code's thumbnails entry {entry!r} is not WIDTHxHEIGHT/FORMAT")
        width, height, kind = int(found[1]), int(found[2]), (found[3] or default_format).upper()
        kind = "JPG" if kind == "JPEG" else kind
        if kind not in TAGS:
            raise ArgumentRefused(f"the G-code asks for a {kind} thumbnail ({entry}); only {', '.join(TAGS)} are written")
        if not 16 <= min(width, height) or max(width, height) > 8192:
            raise ArgumentRefused(f"the G-code asks for a {width}x{height} thumbnail; a side is 16 to 8192 pixels")
        sizes.append((width, height, kind))
    return sizes


def encode_qoi(width: int, height: int, rgba: bytes, channels: int = 4) -> bytes:
    """A QOI image (https://qoiformat.org/qoi-specification.pdf) of ``width`` x ``height`` pixels of 8-bit sRGB,
    ``rgba`` their bytes (``channels`` 3 or 4 a pixel)."""
    if channels not in (3, 4) or len(rgba) != width * height * channels:
        raise ValueError("a QOI image is width x height pixels of 3 or 4 bytes")
    out = bytearray(b"qoif" + struct.pack(">IIBB", width, height, channels, 0))
    index = [(0, 0, 0, 0)] * 64
    previous = (0, 0, 0, 255)
    run = 0
    last = width * height - 1
    for at in range(width * height):
        base = at * channels
        pixel = (rgba[base], rgba[base + 1], rgba[base + 2], rgba[base + 3] if channels == 4 else 255)
        if pixel == previous:
            run += 1
            if run == 62 or at == last:
                out.append(0xC0 | (run - 1))
                run = 0
            continue
        if run:
            out.append(0xC0 | (run - 1))
            run = 0
        slot = (pixel[0] * 3 + pixel[1] * 5 + pixel[2] * 7 + pixel[3] * 11) % 64
        if index[slot] == pixel:
            out.append(slot)
        else:
            index[slot] = pixel
            if pixel[3] == previous[3]:
                dr, dg, db = ((pixel[i] - previous[i] + 128) % 256 - 128 for i in range(3))
                if -2 <= dr <= 1 and -2 <= dg <= 1 and -2 <= db <= 1:
                    out.append(0x40 | (dr + 2) << 4 | (dg + 2) << 2 | (db + 2))
                else:
                    drg, dbg = dr - dg, db - dg
                    if -32 <= dg <= 31 and -8 <= drg <= 7 and -8 <= dbg <= 7:
                        out += bytes((0x80 | (dg + 32), (drg + 8) << 4 | (dbg + 8)))
                    else:
                        out += bytes((0xFE, *pixel[:3]))
            else:
                out += bytes((0xFF, *pixel))
        previous = pixel
    return bytes(out) + b"\x00\x00\x00\x00\x00\x00\x00\x01"


def _encoded(picture: Path, kind: str) -> bytes:
    """The PNG a snapshot wrote, as ``kind`` (PNG, QOI or JPG) says. An image with no transparency is written
    without an alpha channel."""
    import io

    from PIL import Image

    with Image.open(picture) as opened:
        image = opened.convert("RGB")
    buffer = io.BytesIO()
    if kind == "PNG":
        image.save(buffer, "PNG", optimize=True)
    elif kind == "JPG":
        image.save(buffer, "JPEG", quality=90)
    else:
        return encode_qoi(image.width, image.height, image.tobytes(), 3)
    return buffer.getvalue()


def _block_lines(size: tuple[int, int, str], data: bytes) -> tuple[Block, list[str]]:
    """One thumbnail's lines: its begin line, the base64 in lines of ``WRAP`` characters, its end line."""
    width, height, kind = size
    text = base64.b64encode(data).decode("ascii")
    tag = TAGS[kind]
    lines = [f"; {tag} begin {width}x{height} {len(text)}"]
    lines += [f"; {text[at:at + WRAP]}" for at in range(0, len(text), WRAP)]
    lines.append(f"; {tag} end")
    return Block(width, height, kind, len(text)), lines


def _comment(line: bytes) -> bool:
    return line.lstrip().startswith(b";")


def _blank(line: bytes) -> bool:
    return not line.strip()


def _thumbnail_span(lines: list[bytes], start: int) -> int | None:
    """Where the thumbnail block a ``begin`` line opens at ``start`` ends (the index after its ``end`` line)."""
    match = re.match(rb";\s*(thumbnail\w*)\s+begin\b", lines[start])
    if match is None:
        return None
    for at in range(start + 1, len(lines)):
        if re.match(rb";\s*" + re.escape(match[1]) + rb"\s+end\b", lines[at]):
            return at + 1
    return None


def _without_blocks(head: list[bytes]) -> tuple[list[bytes], int]:
    """The header's lines without the thumbnail blocks in them (and the wrapper and the lone ``;`` lines around
    them), and how many blocks were there."""
    kept: list[bytes] = []
    removed = at = 0
    while at < len(head):
        stripped = head[at].strip()
        if stripped in (b"; THUMBNAIL_BLOCK_START", b"; THUMBNAIL_BLOCK_END"):
            at += 1
            continue
        end = _thumbnail_span(head, at)
        if end is not None:
            removed += 1
            at = end
            while kept and kept[-1].strip() == b";":  # the separators a slicer writes around a block
                kept.pop()
            while at < len(head) and head[at].strip() == b";":
                at += 1
            continue
        kept.append(head[at])
        at += 1
    return kept, removed


def write_blocks(gcode: Path, blocks: list[tuple[tuple[int, int, str], bytes]]) -> Thumbnailed:
    """Write encoded thumbnails (each ``((width, height, format), bytes)``) into ``gcode``: after its header
    comment block (``; HEADER_BLOCK_END``, else its leading comment lines), replacing the blocks already
    there. The file is written whole beside itself and moved over it, so a failure leaves it as it was."""
    gcode = Path(gcode)
    with gcode.open("rb") as source:
        head: list[bytes] = []
        for line in source:
            if not (_comment(line) or _blank(line)):
                rest_first = line
                break
            head.append(line)
        else:
            rest_first = b""
        eol = b"\r\n" if (head or [rest_first])[0].endswith(b"\r\n") else b"\n"
        kept, removed = _without_blocks([line.rstrip(b"\r\n") for line in head])
        ends = [at for at, line in enumerate(kept) if line.strip() == b"; HEADER_BLOCK_END"]
        if ends:
            at = ends[0] + 1
        else:
            at = len(kept)
            while at and _blank(kept[at - 1]):
                at -= 1
        before = kept[:at]
        while before and _blank(before[-1]):
            before.pop()
        after = kept[at:]
        while after and _blank(after[0]):
            after.pop(0)
        written: list[Block] = []
        lines: list[str] = []
        for size, data in blocks:
            block, block_lines = _block_lines(size, data)
            written.append(block)
            lines += ([";"] if lines else []) + block_lines
        wrapped = [b"; THUMBNAIL_BLOCK_START", *(line.encode("ascii") for line in lines), b"; THUMBNAIL_BLOCK_END"]
        pieces = [*before, *([b""] if before else []), *wrapped, b"", *after]
        descriptor, name = tempfile.mkstemp(prefix=f".{gcode.name}.", suffix=".part", dir=gcode.parent)
        try:
            with os.fdopen(descriptor, "wb") as target:
                target.write(eol.join(pieces) + eol)
                if rest_first:
                    target.write(rest_first)
                    while chunk := source.read(1 << 20):
                        target.write(chunk)
            try:
                os.chmod(name, gcode.stat().st_mode & 0o7777)
            except OSError:
                pass
            replace_atomic(name, gcode)
        except BaseException:
            try:
                os.unlink(name)
            except OSError:
                pass
            raise
    return Thumbnailed(gcode, tuple(written), removed)


def _asked(gcode: Path) -> list[tuple[int, int, str]]:
    """The sizes and formats the G-code's own ``; thumbnails =`` line asks for (and ``; thumbnails_format =``,
    for an entry with none)."""
    sizes = kind = None
    with gcode.open("rb") as source:
        for line in source:
            if not line.startswith(b";"):
                continue
            key, equals, value = line[1:].partition(b"=")
            if not equals:
                continue
            key = key.strip()
            if key == b"thumbnails":
                sizes = value.decode("ascii", "replace").strip()
            elif key == b"thumbnails_format":
                kind = value.decode("ascii", "replace").strip()
    if not sizes:
        raise ArgumentRefused(f"{gcode.name} asks for no thumbnails: it has no `; thumbnails = WxH/FORMAT, ...` line "
                              "(the printer profile's, which OrcaSlicer writes into the G-code)")
    asked = parse_sizes(sizes, kind or "PNG")
    if not asked:
        raise ArgumentRefused(f"{gcode.name} asks for no thumbnails: its `; thumbnails =` line is empty")
    return asked


def thumbnails_for(document_type: str) -> Any:
    """``cad.<document_type>.thumbnails``: the G-code's thumbnails, drawn from a mesh of that type."""

    def thumbnails(source: Path, *, gcode: Path) -> Thumbnailed:
        """Draw the model into the preview pictures a G-code's printer shows, and write them into the G-code.

        Each size and format the G-code's own `; thumbnails =` line asks for (PNG, QOI or JPG; the printer
        profile writes it) is drawn as `snapshot` draws, and written as the `; thumbnail begin WxH LENGTH` blocks
        (`; thumbnail_QOI begin`, `; thumbnail_JPG begin`) that PrusaSlicer and OrcaSlicer write, after the
        header and before the first G-code, replacing any already there. Run it after a slice that wrote none
        (OrcaSlicer's command line does not). The G-code is otherwise as it was; a failure leaves it so.

        source: the mesh the G-code was sliced from.
        gcode: the G-code to write the thumbnails into.
        """
        from cad.engine import api

        if not Path(gcode).is_file():
            raise ArgumentRefused(f"--gcode {gcode}: no such file")
        asked = _asked(Path(gcode))
        with tempfile.TemporaryDirectory(prefix="cad-thumbnails-") as folder:
            drawn: dict[tuple[int, int], Path] = {}
            for width, height, _kind in asked:
                if (width, height) not in drawn:
                    picture = Path(folder) / f"{width}x{height}.png"
                    api.snapshot(source, picture, width=width, height=height, progress=False)
                    drawn[(width, height)] = picture
            blocks = [((width, height, kind), _encoded(drawn[(width, height)], kind)) for width, height, kind in asked]
        return write_blocks(Path(gcode), blocks)

    thumbnails.__name__ = thumbnails.__qualname__ = "thumbnails"
    thumbnails.__module__ = f"cad.{document_type}"
    return thumbnails

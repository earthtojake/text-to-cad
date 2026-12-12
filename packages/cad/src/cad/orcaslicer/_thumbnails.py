"""The printer-screen thumbnails of a G-code, written as OrcaSlicer's app writes them.

OrcaSlicer draws a G-code's thumbnails from its 3D view, which its command line does not have: a headless slice
names its sizes in its settings (``; thumbnails = 96x96/PNG, 300x300/PNG``) and holds none, so the printer's file
list shows a blank preview. What is here reads the sizes and formats a G-code names (``sizes``), encodes a picture
at each (``encoded``: PNG and JPG with Pillow, QOI with our own encoder, as Pillow reads QOI and does not write it),
and puts the blocks where OrcaSlicer puts them, after the header block, in place of any the file held (``insert``).

The layout is OrcaSlicer's (``GCodeThumbnails::export_thumbnails_to_file``): each picture between ``;
THUMBNAIL_BLOCK_START`` and ``; THUMBNAIL_BLOCK_END``, opened by ``; <tag> begin WxH <length>``, its base64 in
lines of 78 characters each after ``; ``, and closed by ``; <tag> end``. The tag says the format: ``thumbnail``
(PNG), ``thumbnail_JPG`` and ``thumbnail_QOI``, which Prusa's firmware reads.
"""

from __future__ import annotations

import base64
import io
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from cad._internal.refused import ArgumentRefused

#: The formats written, by the name a ``thumbnails`` setting gives each, and the tag of its block.
TAGS = {"PNG": "thumbnail", "JPG": "thumbnail_JPG", "QOI": "thumbnail_QOI"}
# A setting's format other than these is OrcaSlicer's own for one printer's firmware (BTT_TFT, ColPic), whose
# layout is not a block: refused by name rather than written as something the screen does not read.
_ROW = 78
_SETTING = re.compile(r"^; thumbnails = (.*)$", re.M)
_HEADER_END = re.compile(r"^; HEADER_BLOCK_END[ \t]*\r?\n(?:[ \t]*\r?\n)?", re.M)
# A block OrcaSlicer, PrusaSlicer or an earlier run wrote: its begin and end lines with the base64 between, and the
# THUMBNAIL_BLOCK_START and _END lines and the bare ';' lines around it, so a second run leaves one set.
_BLOCK = re.compile(r"(?:^; THUMBNAIL_BLOCK_START[ \t]*\r?\n)?(?:^;?[ \t]*\r?\n)*"
                    r"^; (thumbnail(?:_[A-Z]+)?) begin [^\n]*\n(?:^;[^\n]*\n)*?^; \1 end[ \t]*\r?\n"
                    r"(?:^;[ \t]*\r?\n)*(?:^; THUMBNAIL_BLOCK_END[ \t]*\r?\n)?(?:[ \t]*\r?\n)?", re.M)


def sizes(given: tuple[str, ...], text: str) -> list[tuple[int, int, str]]:
    """The thumbnails to write, ``(width, height, format)``: those given, else those the G-code's own
    ``thumbnails`` setting names. Each is ``WxH`` or ``WxH/FORMAT``, the format PNG where none is named, as
    OrcaSlicer reads the setting."""
    if given:
        entries, where = [entry for value in given for entry in value.split(",")], "--size"
    else:
        found = _SETTING.findall(text)
        if not found or not found[-1].strip():
            raise ArgumentRefused("the G-code names no thumbnails (no '; thumbnails =' setting, or an empty one): "
                                  "give the sizes with --size WxH/FORMAT, e.g. --size 300x300/PNG")
        entries, where = found[-1].split(","), "the G-code's 'thumbnails' setting"
    wanted = []
    for entry in (entry.strip() for entry in entries):
        if not entry:
            continue
        match = re.fullmatch(r"(\d+)\s*x\s*(\d+)(?:\s*/\s*([A-Za-z_]+))?", entry)
        if match is None:
            raise ArgumentRefused(f"{where}: {entry!r} is not a size: WxH or WxH/FORMAT, e.g. 300x300/PNG")
        width, height, kind = int(match[1]), int(match[2]), (match[3] or "PNG").upper()
        if not (0 < width < 1000 and 0 < height < 1000):
            raise ArgumentRefused(f"{where}: {entry!r} is out of range: each side from 1 to 999 pixels, as in "
                                  "OrcaSlicer")
        if kind not in TAGS:
            raise ArgumentRefused(f"{where}: {entry!r} is in {kind}, which is not written: the formats are "
                                  f"{', '.join(TAGS)}")
        wanted.append((width, height, kind))
    if not wanted:
        raise ArgumentRefused(f"{where} names no thumbnail size")
    return wanted


def fitted(picture, width: int, height: int):
    """The picture scaled to fit ``width`` x ``height`` keeping its proportions, centred on a transparent canvas
    of exactly that size: the size the screen asks for, which it draws on its own background."""
    from PIL import Image

    scaled = picture.copy()
    scaled.thumbnail((width, height), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    canvas.paste(scaled, ((width - scaled.width) // 2, (height - scaled.height) // 2))
    return canvas


def encoded(picture, width: int, height: int, kind: str) -> bytes:
    """The picture at one size, in one format's bytes (``TAGS``)."""
    from PIL import Image

    canvas = fitted(picture, width, height)
    if kind == "QOI":
        return qoi(canvas.tobytes(), width, height)
    out = io.BytesIO()
    if kind == "JPG":  # JPEG has no alpha: on white, as OrcaSlicer's own JPG thumbnails are
        flat = Image.new("RGB", canvas.size, (255, 255, 255))
        flat.paste(canvas, mask=canvas.getchannel("A"))
        flat.save(out, "JPEG", quality=90)
    else:
        canvas.save(out, "PNG", optimize=True)
    return out.getvalue()


def qoi(rgba: bytes, width: int, height: int) -> bytes:
    """RGBA pixels as a QOI image, as the specification writes them (https://qoiformat.org/qoi-specification.pdf):
    a 14-byte header (four channels, sRGB with linear alpha), the chunks, and the 8-byte end marker."""
    out = bytearray(b"qoif" + struct.pack(">IIBB", width, height, 4, 0))
    seen = [(0, 0, 0, 0)] * 64
    previous, run = (0, 0, 0, 255), 0
    for start in range(0, len(rgba), 4):
        pixel = (rgba[start], rgba[start + 1], rgba[start + 2], rgba[start + 3])
        if pixel == previous:
            run += 1
            if run == 62:  # QOI_OP_RUN holds 1 to 62
                out.append(0xC0 | (run - 1))
                run = 0
            continue
        if run:
            out.append(0xC0 | (run - 1))
            run = 0
        red, green, blue, alpha = pixel
        slot = (red * 3 + green * 5 + blue * 7 + alpha * 11) % 64
        if seen[slot] == pixel:
            out.append(slot)  # QOI_OP_INDEX
        else:
            seen[slot] = pixel
            if alpha == previous[3]:
                dr = (red - previous[0] + 128) % 256 - 128  # differences wrap, as unsigned bytes do
                dg = (green - previous[1] + 128) % 256 - 128
                db = (blue - previous[2] + 128) % 256 - 128
                if -2 <= dr <= 1 and -2 <= dg <= 1 and -2 <= db <= 1:
                    out.append(0x40 | (dr + 2) << 4 | (dg + 2) << 2 | (db + 2))  # QOI_OP_DIFF
                elif -32 <= dg <= 31 and -8 <= dr - dg <= 7 and -8 <= db - dg <= 7:
                    out += bytes((0x80 | (dg + 32), (dr - dg + 8) << 4 | (db - dg + 8)))  # QOI_OP_LUMA
                else:
                    out += bytes((0xFE, red, green, blue))  # QOI_OP_RGB
            else:
                out += bytes((0xFF, red, green, blue, alpha))  # QOI_OP_RGBA
        previous = pixel
    if run:
        out.append(0xC0 | (run - 1))
    return bytes(out + b"\x00" * 7 + b"\x01")


def blocks(picture, wanted: list[tuple[int, int, str]]) -> str:
    """The thumbnail blocks for every size, in OrcaSlicer's layout and order."""
    text = []
    for width, height, kind in wanted:
        data = base64.b64encode(encoded(picture, width, height, kind)).decode("ascii")
        rows = "".join(f"; {data[start:start + _ROW]}\n" for start in range(0, len(data), _ROW))
        tag = TAGS[kind]
        text.append(f"; THUMBNAIL_BLOCK_START\n\n;\n; {tag} begin {width}x{height} {len(data)}\n{rows}; {tag} end\n"
                    "; THUMBNAIL_BLOCK_END\n\n")
    return "".join(text)


def insert(text: str, written: str) -> tuple[str, int]:
    """The G-code with ``written`` in place of every thumbnail block it held, where OrcaSlicer puts them: after the
    header block where there is one, else at the top. Also how many blocks it held."""
    held = len(_BLOCK.findall(text))
    text = _BLOCK.sub("", text)
    header = _HEADER_END.search(text)
    at = header.end() if header else 0
    return text[:at] + written + text[at:], held


def write(path: Path, image: Path, given: tuple[str, ...]) -> tuple[list[tuple[int, int, str]], int]:
    """Write the thumbnails into the G-code at ``path`` from the picture at ``image``: the sizes written and how
    many blocks the file held before. The file is replaced whole, never left half-written."""
    from PIL import Image, UnidentifiedImageError

    from cad._internal.atomic_replace import replace_atomic

    raw = path.read_bytes()
    # A G-code is ASCII; its comments may hold a name in UTF-8. Undecodable bytes go back out as they came in.
    text = raw.decode("utf-8", errors="surrogateescape")
    wanted = sizes(given, text)
    try:
        with Image.open(image) as opened:
            picture = opened.convert("RGBA")
    except (OSError, UnidentifiedImageError) as error:
        raise ArgumentRefused(f"--image {image}: not a picture this can read ({error})") from None
    updated, held = insert(text, blocks(picture, wanted))
    temporary = path.with_name(f".{path.name}.thumbnails.tmp")
    try:
        temporary.write_bytes(updated.encode("utf-8", errors="surrogateescape"))
        replace_atomic(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return wanted, held


@dataclass(frozen=True)
class Thumbnails:
    """The thumbnails written into a G-code: the file, each size as ``WxH/FORMAT`` in the order written, and how
    many thumbnail blocks the file held before, all replaced."""

    path: Path
    sizes: tuple[str, ...]
    replaced: int

    def human_lines(self) -> list[str]:
        return [f"{self.path}: {', '.join(self.sizes)}"
                + (f" (in place of {self.replaced} held before)" if self.replaced else "")]


def thumbnails(path: Path, *, image: Path, size: tuple[str, ...] = ()) -> Thumbnails:
    """Write a picture into a G-code as the thumbnails its printer's screen shows.

    OrcaSlicer's app draws a G-code's thumbnails from its 3D view; its command line has none, and writes the
    sizes its printer profile asks for (``; thumbnails = 96x96/PNG, 300x300/PNG``) with no picture, so the
    printer's file list shows a blank preview. This writes ``image`` at each of those sizes, scaled to fit and
    centred on a transparent background, in OrcaSlicer's layout: after the header block, in place of any
    thumbnails the file held, each in the format the setting names (PNG, JPG, or QOI, which Prusa's firmware
    reads). The file is replaced whole.

    path: the .gcode file, as OrcaSlicer's command line wrote it.
    image: the picture to show, e.g. a snapshot of the sliced model (cad snapshot part.stl part.png).
    size: a thumbnail to write in place of the G-code's own setting, WxH or WxH/FORMAT (PNG, JPG or QOI;
        PNG where none is named); once per size.
    """
    source = Path(path).expanduser().resolve()
    wanted, held = write(source, Path(image).expanduser(), tuple(size))
    return Thumbnails(source, tuple(f"{width}x{height}/{kind}" for width, height, kind in wanted), held)

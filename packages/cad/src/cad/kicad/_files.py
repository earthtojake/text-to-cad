"""What a KiCad project's own files name, read with the standard library alone: the project's root sheet, the
sheet files of a schematic's hierarchy, the libraries a library table lists, and KiCad's quoting.

:func:`scan` reads one S-expression into nested lists of strings, each quoted atom unescaped as KiCad's reader
does (:func:`unescape`): enough for these few shapes, and nothing of what a board's or a schematic's items mean.
KiCad's checks and exports run on a project's root sheet (:func:`root_sheet`); a share carries a schematic's every
sheet (:func:`sheet_files`) and the libraries its project's tables list (:func:`library_uris`); a board's 3D model
names are KiCad's quoting (``_models3d``). Nothing here needs the extra, so the server imports it as it imports
``_program``.
"""

from __future__ import annotations

import re
from pathlib import Path

__all__ = ["is_number", "library_uris", "root_sheet", "scan", "sheet_files", "unescape"]

_TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))', re.DOTALL)
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?\Z")
_ESCAPE = re.compile(r"\\(?:x([0-9A-Fa-f]{1,2})|([0-7]{1,3})|(.))", re.DOTALL)
_CONTROL = {'"': '"', "\\": "\\", "a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v",
            "x": "x"}


def unescape(text: str) -> str:
    r"""A quoted atom's text, between its quotes as the file writes it, as KiCad's reader (``DSNLEXER``) reads it:
    ``\"`` and ``\\`` the character, ``\a \b \f \n \r \t \v`` the control characters, ``\x`` and one or two hex
    digits or ``\`` and one to three octal digits a byte (bytes in a row are UTF-8), ``\x`` alone an ``x``, and any
    other backslash itself (``C:\Users`` reads as written)."""
    if "\\" not in text:
        return text
    out, position = bytearray(), 0
    for match in _ESCAPE.finditer(text):
        out += text[position:match.start()].encode("utf-8")
        hexadecimal, octal, char = match.groups()
        if hexadecimal is not None:
            out.append(int(hexadecimal, 16))
        elif octal is not None:
            out.append(int(octal, 8) & 0xFF)
        else:
            out += _CONTROL.get(char, "\\" + char).encode("utf-8")
        position = match.end()
    out += text[position:].encode("utf-8")
    return out.decode("utf-8", errors="replace")


def is_number(text: str) -> bool:
    """Whether KiCad reads the bare atom ``text`` as a number."""
    return _NUMBER.match(text) is not None


def scan(text: str) -> list:
    """The one S-expression ``text`` holds, as nested lists of its atoms (strings, a quoted one unescaped);
    ``ValueError`` for text that is not one."""
    stack: list[list] = []
    root: list | None = None
    position = 0
    for match in _TOKEN.finditer(text):
        if match.start() != position:
            break
        position = match.end()
        opened, closed, quoted, bare = match.groups()
        if opened:
            if not stack and root is not None:
                raise ValueError("more than one expression at the top level")
            node: list = []
            (stack[-1] if stack else []).append(node)
            root = root if stack else node
            stack.append(node)
        elif closed:
            if not stack:
                raise ValueError("a ')' closes nothing")
            stack.pop()
        elif not stack:
            raise ValueError("an atom outside any list")
        else:
            stack[-1].append(unescape(quoted) if quoted is not None else bare)
    if text[position:].strip() or stack or root is None:
        raise ValueError("not one well-formed S-expression")
    return root


def _children(node: list, head: str) -> list[list]:
    return [child for child in node[1:] if isinstance(child, list) and child and child[0] == head]


def _read(path: Path, head: str) -> list:
    try:
        tree = scan(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        raise ValueError(f"{path.name} is not UTF-8 text") from None
    if not tree or tree[0] != head:
        raise ValueError(f"{path.name} is not a {head}")
    return tree


def root_sheet(path: Path | str) -> Path:
    """The root sheet of the project the schematic ``path`` belongs to: the ``<project>.kicad_sch`` beside a
    ``.kicad_pro`` in its folder (the first by name), else ``path`` itself."""
    sheet = Path(path).expanduser().resolve()
    for project in sorted(sheet.parent.glob("*.kicad_pro")):
        if project.with_suffix(".kicad_sch").is_file():
            return project.with_suffix(".kicad_sch")
    return sheet


def sheet_files(path: Path | str) -> list[Path]:
    """Every file of the hierarchy the schematic ``path`` is drawn in, from its project's root sheet
    (:func:`root_sheet`), each once, the root first: each sheet's ``(sheet ...)`` followed by its ``Sheetfile``
    property (``Sheet file`` before KiCad 7), relative to the file that draws it. A sheet whose file is not there
    adds none; a file outside its project's hierarchy is a root of its own. ``ValueError`` for a file that is no
    schematic and for a sheet that draws itself."""
    sheet = Path(path).expanduser().resolve()
    found = _hierarchy(root_sheet(sheet))
    return found if sheet in found else _hierarchy(sheet)


def _hierarchy(root: Path) -> list[Path]:
    found: dict[Path, None] = {}

    def walk(file: Path, chain: tuple[Path, ...]) -> None:
        found[file] = None
        for item in _children(_read(file, "kicad_sch"), "sheet"):
            named = {str(prop[1]): str(prop[2]) for prop in _children(item, "property") if len(prop) > 2}
            name = named.get("Sheetfile") or named.get("Sheet file") or ""
            child = (file.parent / name).resolve()
            if not child.is_file():
                continue
            if child in chain:
                raise ValueError(f"the sheet {name} contains itself")
            if child not in found:
                walk(child, (*chain, child))

    walk(root, (root,))
    return list(found)


def library_uris(table: Path | str) -> list[str]:
    """The ``uri`` of each library a KiCad library table lists (``fp-lib-table``, ``sym-lib-table``: its ``(lib
    (name ...) (uri ...) ...)`` rows), as written. ``ValueError`` for a table that does not read as one."""
    tree = scan(Path(table).read_text(encoding="utf-8"))
    return [str(uri[1]) for library in _children(tree, "lib") for uri in _children(library, "uri")[:1]
            if len(uri) > 1 and str(uri[1])]

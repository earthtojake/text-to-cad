"""The digest of the sources the core's binaries are built from: the core (src/, include/), its build scripts and
the pins they read (scripts/) and OCCT's licence texts (licenses/). Not VERSION, which names OCCT's release (the
scripts' pins hold it), nor the checks (tools/, bench/) or the hosts' JavaScript, which no wheel carries. cad's wheel
carries it (cad._libcad.SOURCES, written by scripts/release/wheel_contents.py build), so a wheel says which core it
was built from, and what is kept of a read names the reader that made it (cad._engine.render.stills). Each file's
bytes are read with CRLF as LF, so a Windows checkout's digest is a Linux one's.

    sources.py                          the tree's digest
    sources.py --wheel WHEEL            the digest WHEEL carries (none: an empty line, exit 1)
"""
from __future__ import annotations

import hashlib
import io
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
FOLDERS = ("src", "include", "scripts", "licenses")
# What a build or a checkout leaves beside the sources: none of it is one.
SKIP = {"__pycache__", "SOURCES", "modules"}
ENTRY = "cad/_libcad/SOURCES"


def files(root: Path = HERE) -> list[str]:
    found = []
    for folder in FOLDERS:
        for path in sorted((root / folder).rglob("*")):
            relative = path.relative_to(root)
            if path.is_file() and not SKIP & set(relative.parts) and path.suffix not in (".pyc", ".so", ".dylib", ".dll"):
                found.append(relative.as_posix())
    return sorted(found)


def digest(root: Path = HERE) -> str:
    total = hashlib.sha256()
    for name in files(root):
        data = (root / name).read_bytes().replace(b"\r\n", b"\n")
        total.update(f"{name}\0{len(data)}\0".encode())
        total.update(data)
    return total.hexdigest()


def carried(data: bytes) -> str | None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(ENTRY).decode().strip() if ENTRY in archive.namelist() else None


def main(argv: list[str]) -> int:
    if not argv:
        print(digest())
        return 0
    if argv[0] == "--wheel" and len(argv) == 2:
        found = carried(Path(argv[1]).read_bytes())
        print(found or "")
        return 0 if found else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

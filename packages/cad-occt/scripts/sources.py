"""The digest of the sources cad-occt's binaries and package are built from: the core (src/, include/), its build
scripts and the pins they read (scripts/), the Python package (python/cad_occt/), its metadata and wheel layout
(pyproject.toml, setup.py) and OCCT's licence texts (licenses/). Not VERSION, which names a release of them, nor the
checks (tools/, bench/) or the hosts' JavaScript, which no wheel carries. scripts/wheel.sh writes it into every wheel
(cad_occt.SOURCES), so a wheel says which sources it was built from, and the same digest of a tree says whether a
published version is that tree's: a change to the sources under a VERSION PyPI already holds is refused
(cad-occt.yml), and a release of cad whose tree is not the one its pinned cad-occt was built from does not ship
(release-publish.yml). Each file's bytes are read with CRLF as LF, so a Windows checkout's digest is a Linux one's.

    sources.py                          the tree's digest
    sources.py --wheel WHEEL            the digest WHEEL carries (none: an empty line, exit 1)
    sources.py --pypi [--require] [--tags TAG,...]
        PyPI's cad-occt at VERSION held to the tree: each of its wheels (or those of the platform TAGs, each of which
        must be there) built from the tree's sources, exit 0; one built from others, or carrying no digest, exit 1.
        PyPI holding no such version is exit 0 (the version is new), or with --require exit 1.
"""
from __future__ import annotations

import hashlib
import io
import json
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
FOLDERS = ("src", "include", "scripts", "python/cad_occt", "licenses")
FILES = ("pyproject.toml", "setup.py")
# What a build or a checkout leaves beside the sources: none of it is one.
SKIP = {"__pycache__", "SOURCES", "modules"}
ENTRY = "cad_occt/SOURCES"


def files(root: Path = HERE) -> list[str]:
    found = [name for name in FILES if (root / name).is_file()]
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


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as answer:
        return answer.read()


def pypi(require: bool, tags: list[str]) -> int:
    version = (HERE / "VERSION").read_text(encoding="utf-8").strip()
    tree = digest()
    try:
        release = json.loads(_get(f"https://pypi.org/pypi/cad-occt/{version}/json"))
    except urllib.error.HTTPError as error:
        if error.code != 404:
            print(f"::error::PyPI answered {error.code} for cad-occt {version}")
            return 1
        if require:
            print(f"::error::PyPI holds no cad-occt {version}, which cad requires")
            return 1
        print(f"PyPI holds no cad-occt {version}: a new version, whose sources are this tree's ({tree[:16]})")
        return 0
    wheels = [entry for entry in release["urls"] if entry["filename"].endswith(".whl")]
    if tags:
        wheels = [entry for entry in wheels if any(entry["filename"].endswith(f"-py3-none-{tag}.whl") for tag in tags)]
        missing = [tag for tag in tags if not any(entry["filename"].endswith(f"-{tag}.whl") for entry in wheels)]
        if missing:
            print(f"::error::PyPI's cad-occt {version} has no wheel for {', '.join(missing)}")
            return 1
    apart = []
    for entry in wheels:
        found = carried(_get(entry["url"]))
        print(f"{entry['filename']}: built from {found[:16] if found else 'sources it does not name'}")
        if found != tree:
            apart.append(entry["filename"])
    if apart:
        print(f"::error::PyPI's cad-occt {version} was built from other sources than this tree's ({tree[:16]}): "
              f"{', '.join(apart)}. A change to packages/cad-occt's sources is a new cad-occt: bump the build number "
              "in packages/cad-occt/VERSION (and publish it before a release of cad pins it)")
        return 1
    print(f"PyPI's cad-occt {version} is this tree's ({tree[:16]})")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        print(digest())
        return 0
    if argv[0] == "--wheel" and len(argv) == 2:
        found = carried(Path(argv[1]).read_bytes())
        print(found or "")
        return 0 if found else 1
    if argv[0] == "--pypi":
        rest = argv[1:]
        require = "--require" in rest
        tags = rest[rest.index("--tags") + 1].split(",") if "--tags" in rest else []
        return pypi(require, tags)
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Releases of this source tree, as wheels, for the rehearsals of the install command and of cad's updates.

``release``: this source tree's library and its alias ``cad-server`` (which the updaters of 0.10.0 to 0.11.11 install a
release by) as wheels of release ``version``, with the cad-occt wheel cad requires beside them (``cad_occt``) (the library's ``build123d`` extra naming nothing, and no packaged
runtime: the kernel's install is uv's, and nothing here serves a page). ``forget`` takes what uv kept of such wheels
out of its cache again. Used by ``scripts/test/rehearse-update.py`` and ``scripts/test/real-install.py``, whose private
computers (``scripts/test/real_computer.py``) hold the state folder, flat, as cad keeps it.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import os
import shutil
import stat
import tempfile
import tomllib
import zipfile
from pathlib import Path

from tests.python.support.paths import LIBRARY, REPO_ROOT

# Each release's wheels, by distribution: its project, its packages, and what its wheel carries at its root (its name
# there, and its path in the project): cad, and cad-server, its alias, which the updaters of 0.10.0 to 0.11.11 install
# a release by.
DISTRIBUTIONS = {"cad": (LIBRARY, ("cad", "cadgen", "cad_server", "cad_mcp"),
                         {"cad.pth": "cad.pth", "cad.start": "cad.start"}),
                 "cad-server": (REPO_ROOT / "packages" / "aliases" / "cad-server", (), {})}


def _is_junction(path: Path) -> bool:
    """Whether ``path`` is a Windows junction. ``os.path.isjunction`` is new in Python 3.12; on 3.11 the
    entry's reparse tag says it. Nothing else has junctions."""
    if hasattr(os.path, "isjunction"):
        return os.path.isjunction(path)
    if os.name != "nt":
        return False
    try:
        return getattr(os.lstat(path), "st_reparse_tag", 0) == stat.IO_REPARSE_TAG_MOUNT_POINT
    except OSError:
        return False


def wheel(distribution: str, version: str, folder: Path, replace: dict[str, bytes] | None = None) -> Path:
    """This source tree's ``distribution`` as a wheel of release ``version``: its packages and package data
    but the built runtime (``_runtime``: nothing here serves a page), what it carries at its root, its dependencies -- the library pinned at ``version``
    -- and command as ``pyproject.toml`` declares them, and a ``build123d`` extra that names nothing. ``replace``: files
    of its packages, by their path in the wheel, given other bytes in the wheel alone (a variant of the release a
    rehearsal publishes: the source tree is never written)."""
    source, packages, roots = DISTRIBUTIONS[distribution]
    project = tomllib.loads((source / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    stem = distribution.replace("-", "_")
    info = f"{stem}-{version}.dist-info"
    files: dict[str, bytes] = {name: (source / path).read_bytes() for name, path in roots.items()}
    for top in packages:
        package = source / "src" / top
        for path in sorted(package.rglob("*")):
            parts = path.relative_to(package).parts
            if (path.is_file() and parts[0] != "_runtime" and "__pycache__" not in parts and path.suffix != ".pyc"
                    and not path.name.startswith(".")):
                files["/".join((top, *parts))] = path.read_bytes()
    for name, data in (replace or {}).items():
        if name.split("/", 1)[0] in packages:
            if name not in files:
                raise FileNotFoundError(f"{distribution} {version} has no {name} to replace")
            files[name] = data
    requirements =[f"cad=={version}" if requirement.startswith("cad==") else requirement
                    for requirement in project["dependencies"]]
    metadata = ["Metadata-Version: 2.4", f"Name: {distribution}", f"Version: {version}",
                f"Requires-Python: {project['requires-python']}",
                *(f"Requires-Dist: {requirement}" for requirement in requirements), "Provides-Extra: build123d"]
    files[f"{info}/METADATA"] = ("\n".join(metadata) + "\n").encode("utf-8")
    files[f"{info}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: text-to-cad tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    files[f"{info}/entry_points.txt"] = ("[console_scripts]\n" + "".join(
        f"{name} = {target}\n" for name, target in project.get("scripts", {}).items())).encode("utf-8")
    record = [f"{name},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}"
              for name, data in files.items()]
    files[f"{info}/RECORD"] = ("\n".join([*record, f"{info}/RECORD,,"]) + "\n").encode("utf-8")
    out = folder / f"{stem}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out


def release(version: str, folder: Path, replace: dict[str, bytes] | None = None) -> None:
    """Release ``version`` published to ``folder``: cad's wheel and its alias cad-server's (``replace``: as ``wheel``
    takes it), and in its ``cad-occt`` folder the cad-occt wheel cad requires (``cad_occt``)."""
    for distribution in DISTRIBUTIONS:
        wheel(distribution, version, folder, replace)
    cad_occt(folder / "cad-occt")


def cad_occt(folder: Path) -> Path:
    """cad-occt as this source tree holds it, at its own version (``packages/cad-occt/VERSION``, which cad pins), as
    a wheel in ``folder``: its package, with the native library its ``scripts/library.sh`` built into its ``dist/``
    where there is one, the page's module its ``scripts/core.sh`` built there where there is one (in ``modules/``,
    laid out as its ``scripts/wheel.sh`` lays it out: the manifest, OCCT's licence texts and the notice beside it),
    and OCCT's licence texts. Tagged ``py3-none-any`` though it may hold this machine's library: a rehearsal installs
    it on the machine that built it, and no index ever holds it. Without a library, its first read is refused in one
    line, as the source tree's is; without a module, so is a page's request for it."""
    source = REPO_ROOT / "packages" / "cad-occt"
    version = (source / "VERSION").read_text(encoding="utf-8").strip()
    info = f"cad_occt-{version}.dist-info"
    package = source / "python" / "cad_occt"
    files = {f"cad_occt/{module.name}": module.read_bytes() for module in sorted(package.glob("*.py"))}
    for name in ("libcad_occt.so", "libcad_occt.dylib", "cad_occt.dll"):
        if (source / "dist" / name).is_file():
            files[f"cad_occt/{name}"] = (source / "dist" / name).read_bytes()
    for text in sorted((source / "licenses").glob("*.txt")):
        files[f"cad_occt/licenses/{text.name}"] = text.read_bytes()
    if (source / "dist" / "cad-occt.wasm").is_file():
        with tempfile.TemporaryDirectory(prefix="cad-occt-modules-") as scratch:
            modules = Path(scratch)
            shutil.copy(source / "dist" / "cad-occt.wasm", modules / "cad-occt.wasm")
            _modules_layout().lay_out(modules, source / "licenses")
            for laid in sorted(modules.iterdir()):
                files[f"cad_occt/modules/{laid.name}"] = laid.read_bytes()
    files[f"{info}/METADATA"] = f"Metadata-Version: 2.4\nName: cad-occt\nVersion: {version}\n".encode("utf-8")
    files[f"{info}/WHEEL"] = b"Wheel-Version: 1.0\nGenerator: text-to-cad tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    record = [f"{name},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}"
              for name, data in files.items()]
    files[f"{info}/RECORD"] = ("\n".join([*record, f"{info}/RECORD,,"]) + "\n").encode("utf-8")
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"cad_occt-{version}-py3-none-any.whl"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out


def _modules_layout():
    """cad-occt's own layout of its modules' folder (``python/cad_occt/_modules.py``), by its file: it imports nothing
    of the package, which needs its own installation to import."""
    path = REPO_ROOT / "packages" / "cad-occt" / "python" / "cad_occt" / "_modules.py"
    spec = importlib.util.spec_from_file_location("cad_occt_modules_layout", path)
    layout = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(layout)
    return layout


def forget(uv_cache: Path, versions: tuple[str, ...]) -> list[str]:
    """This run's wheels taken out of uv's cache: uv keeps each wheel a folder of wheels served it --
    its unpacked archive, and the index entry that names it -- after the folder is gone, about 5 MB a
    wheel. Found by what they are (``<distribution>-<version>.dist-info``, the entries named by the
    version), so nothing else of the cache is touched, and nothing at all where uv lays its cache out
    otherwise."""
    removed: list[str] = []
    root = uv_cache.resolve()
    names = [(distribution.replace("-", "_"), distribution) for distribution in DISTRIBUTIONS]
    for version in versions:
        for stem, _name in names:
            for found in root.glob(f"archive-v*/*/{stem}-{version}.dist-info"):
                shutil.rmtree(found.parent, ignore_errors=True)
                removed.append(str(found.parent))
        for entry in (entry for _stem, name in names for entry in root.glob(f"wheels-v*/index/*/{name}/{version}-*")):
            # A link to the archive (on Windows perhaps a junction: taken out, never followed), or its lock
            # or revision file; a real folder is not one of these, and is left.
            try:
                if entry.is_symlink() or _is_junction(entry):
                    try:
                        entry.unlink()
                    except OSError:
                        os.rmdir(entry)
                elif entry.is_file():
                    entry.unlink()
                else:
                    continue
            except OSError:
                continue
            removed.append(str(entry))
    for folder in (folder for _stem, name in names for folder in root.glob(f"wheels-v*/index/*/{name}")):
        for empty in (folder, folder.parent):
            try:
                empty.rmdir()  # only an empty one: an index another run shares keeps its entries
            except OSError:
                break
    return removed

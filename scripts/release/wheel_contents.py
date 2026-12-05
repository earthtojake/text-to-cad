"""Stage a clean wheel build, build cad's wheel with the core in it, and verify its bundled runtime against source.

    wheel_contents.py stage SOURCE DEST       a clean copy of a project to build
    wheel_contents.py verify WHEEL PACKAGE    the wheel's runtime is the package's, byte for byte
    wheel_contents.py build OUT [--library FILE] [--platform TAG]
        cad's wheel for one platform, into OUT: packages/cad staged, and into the copy's src/cad/_libcad/ what
        packages/libcad built (packages/libcad/README.md) -- the native library (FILE, else the one its
        scripts/library.sh left in its dist/ for this system), OCCT's licence texts and the notice in licenses/, and
        the digest of the core's sources (scripts/sources.py) as SOURCES -- then built (`python -m build --wheel`,
        else `uv build --wheel`, else `pip wheel`) and tagged py3-none-TAG (a manylinux tag the library's build holds
        to, say), else this machine's platform. The page's module goes in with the page's build (_static/viewer/libcad,
        scripts/bundle/bundle.sh). The source tree is never written. Prints the wheel.
    wheel_contents.py build OUT --cores DIR
        cad's wheel for each platform a release ships, into OUT: one for each folder DIR holds, as Publish Release's
        core job hands a platform's over (cad-core-<target>: that platform's native library, and `platform`, a
        file holding its wheel's tag). A folder with no library, or more than one, or no tag, builds nothing.
        Prints each wheel.
"""

from __future__ import annotations

import argparse
import importlib.util
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[2]
CAD = REPO_ROOT / "packages" / "cad"
LIBCAD = REPO_ROOT / "packages" / "libcad"
NATIVE = {"linux": "libcad.so", "darwin": "libcad.dylib", "win32": "libcad.dll"}

def stage_package(source: Path, destination: Path) -> None:
    def ignore(directory, names):
        return [name for name in names if
                name == "__pycache__" or name.endswith((".pyc", ".egg-info")) or
                (Path(directory) == source and name in {"build", "dist"})]

    shutil.copytree(source, destination, ignore=ignore)


def verify_runtime(wheel: Path, package: Path) -> int:
    runtime = package / "src" / "cad" / "_static"
    expected = {
        "cad/_static/" + path.relative_to(runtime).as_posix(): path
        for path in runtime.rglob("*") if path.is_file()
    }
    if not expected:
        raise ValueError(f"No bundled runtime files in {runtime}; run scripts/bundle/bundle.sh")
    with zipfile.ZipFile(wheel) as archive:
        entries = [entry for entry in archive.infolist()
                   if entry.filename.startswith("cad/_static/") and not entry.is_dir()]
        counts = Counter(entry.filename for entry in entries)
        missing = sorted(expected.keys() - counts.keys())
        extra = sorted(counts.keys() - expected.keys())
        duplicates = sorted(name for name, count in counts.items() if count != 1)
        changed = sorted(name for name in expected.keys() & counts.keys()
                         if archive.read(name) != expected[name].read_bytes())
    problems = [("missing", missing), ("extra", extra), ("duplicate", duplicates),
                ("different bytes", changed)]
    details = [f"{label}: {', '.join(names)}" for label, names in problems if names]
    if details:
        raise ValueError("Wheel runtime differs from bundled source:\n" + "\n".join(details))
    return len(expected)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lay_core(core: Path, library: Path) -> None:
    """Into ``core`` (a staged ``cad/_libcad``), what cad's wheel carries of libcad: ``library``, the licence texts and
    the sources' digest."""
    if library.name not in NATIVE.values() or not library.is_file():
        raise ValueError(f"{library} is no native library of libcad's ({', '.join(NATIVE.values())}): "
                         "packages/libcad/scripts/library.sh builds it")
    shutil.copy2(library, core / library.name)
    (core / "licenses").mkdir()
    for text in sorted((LIBCAD / "licenses").glob("*.txt")):
        shutil.copy2(text, core / "licenses" / text.name)
    sources = _load("libcad_sources", LIBCAD / "scripts" / "sources.py")
    (core / "SOURCES").write_text(sources.digest() + "\n", encoding="utf-8")


def wheel_command(source: Path, out: Path, options: list[str] = ()) -> list[str]:
    """The command that builds SOURCE's wheel into OUT, with each of OPTIONS as a build backend setting: `python -m
    build` where this interpreter has it, else uv where it is on PATH, else pip, which every Python carries."""
    if importlib.util.find_spec("build") is not None:  # build and uv name it --config-setting, pip --config-settings
        return [sys.executable, "-m", "build", "--wheel", "--outdir", str(out),
                *(f"--config-setting={option}" for option in options), str(source)]
    if shutil.which("uv"):
        return ["uv", "build", "--wheel", "--out-dir", str(out), *(f"--config-setting={option}" for option in options),
                str(source)]
    return [sys.executable, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", str(out),
            *(f"--config-settings={option}" for option in options), str(source)]


def build(out: Path, library: Path | None, platform: str | None, dist: Path = LIBCAD / "dist") -> Path:
    """cad's wheel for one platform, built from a staged copy with the core laid in (see the module)."""
    library = library or dist / NATIVE.get(sys.platform, NATIVE["linux"])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cad-wheel-") as scratch:
        stage = Path(scratch) / "cad"
        stage_package(CAD, stage)
        lay_core(stage / "src" / "cad" / "_libcad", library)
        before = set(out.glob("cad-*.whl"))
        options = [f"--build-option=--plat-name={platform}"] if platform else []
        done = subprocess.run(wheel_command(stage, out, options), capture_output=True, text=True)
        if done.returncode != 0:
            raise ValueError(f"cad's wheel did not build:\n{(done.stdout + done.stderr)[-4000:]}")
    built = sorted(set(out.glob("cad-*.whl")) - before) or sorted(out.glob("cad-*.whl"))
    wanted = [wheel for wheel in built if platform is None or wheel.name.endswith(f"-py3-none-{platform}.whl")]
    if len(wanted) != 1:
        raise ValueError(f"no single cad wheel{' for ' + platform if platform else ''} in {out}: "
                         f"{[wheel.name for wheel in built]}")
    return wanted[0]


def cores(folder: Path) -> list[tuple[Path, str]]:
    """What each platform's folder of ``folder`` holds, as Publish Release's core job hands it over
    (``cad-core-<target>``): its native library and its wheel's platform tag, the text of its ``platform`` file. In
    the folders' order by name; a folder that holds no library, more than one, or no tag is refused, and so is a
    ``folder`` that holds none, or two for one tag."""
    found = []
    for core in sorted(path for path in folder.glob("cad-core-*") if path.is_dir()):
        libraries = [core / name for name in sorted(set(NATIVE.values())) if (core / name).is_file()]
        if len(libraries) != 1:
            raise ValueError(f"{core} holds {', '.join(path.name for path in libraries) or 'no native library'}, "
                             f"not one of {', '.join(sorted(set(NATIVE.values())))}")
        tag = (core / "platform").read_text(encoding="utf-8").strip() if (core / "platform").is_file() else ""
        if not re.fullmatch(r"[A-Za-z0-9_]+", tag):
            raise ValueError(f"{core / 'platform'} names no platform tag of a wheel ({tag!r})")
        found.append((libraries[0], tag))
    if not found:
        raise ValueError(f"{folder} holds no cad-core-<target> folder")
    tags = [tag for _, tag in found]
    if len(set(tags)) != len(tags):
        raise ValueError(f"{folder} holds two folders for one platform: {', '.join(tags)}")
    return found


if __name__ == "__main__":
    usage = __doc__.split("\n\n", 1)[1]
    if len(sys.argv) >= 2 and sys.argv[1] == "build":
        parser = argparse.ArgumentParser(prog="wheel_contents.py build")
        parser.add_argument("out", type=Path)
        parser.add_argument("--library", type=Path)
        parser.add_argument("--platform")
        parser.add_argument("--cores", type=Path)
        args = parser.parse_args(sys.argv[2:])
        if args.cores and (args.library or args.platform):
            parser.error("--cores names each platform's library and tag: no --library or --platform beside it")
        try:
            if args.cores:
                for library, platform in cores(args.cores.resolve()):
                    print(build(args.out.resolve(), library, platform), flush=True)
            else:
                print(build(args.out.resolve(), args.library and args.library.resolve(), args.platform))
        except ValueError as error:
            raise SystemExit(str(error)) from error
        raise SystemExit(0)
    if len(sys.argv) != 4 or sys.argv[1] not in {"stage", "verify"}:
        raise SystemExit(usage)
    try:
        if sys.argv[1] == "stage":
            stage_package(Path(sys.argv[2]), Path(sys.argv[3]))
        else:
            count = verify_runtime(Path(sys.argv[2]), Path(sys.argv[3]))
            print(f"Wheel runtime exactly matches bundled source ({count} files, identical bytes).")
    except ValueError as error:
        raise SystemExit(str(error)) from error

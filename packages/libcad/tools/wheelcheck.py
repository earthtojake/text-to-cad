"""What CI holds of the core in each platform's wheel of cad (.github/workflows/wheels.yml, release-publish.yml): the
native library as built, cad's wheel as built, and one platform's answers against another's.

    python tools/wheelcheck.py library LIB [--record FILE]
    python tools/wheelcheck.py wheel WHEEL --library-record FILE [--record FILE]
    python tools/wheelcheck.py install WHEEL --document FILE
    python tools/wheelcheck.py compare REF_DIR OUT_DIR [--record FILE]
    python tools/wheelcheck.py summary RECORDS_DIR --reference TARGET   # Markdown, for the run's summary

``library``: the library exports the ABI's functions (include/libcad.h) and no other symbol, and needs nothing but
the system's own libraries (ALLOWED, per format: no C++ runtime, no X11, OpenGL, fontconfig or FreeType); a
macOS library is built for macOS 11.0 (MACOS_DEPLOYMENT_TARGET, scripts/occt-config.sh) and signed. Read with the
platform's own tools: readelf and nm (ELF), otool, nm and codesign (Mach-O), objdump (PE).

``wheel``: the wheel is cad's at its release (VERSION) and a platform's, it carries that very library (by its SHA-256)
and no other, OCCT's licence texts and the notice, no page module (that ships in _static), and the digest of this tree's core
sources; its metadata requires no libcad; a manylinux wheel is one auditwheel (on PATH) finds consistent with its tag.

``install``: the wheel, on its own platform, installed by pip into a fresh environment of the Python that runs this,
with what it requires (from the index), and run from a folder that is no checkout, on state, cache and record
folders of its own, no update looked for and nothing counted as a person's use: ``cad --version`` ends with ``cad <VERSION>``, the loader loads the library, ``cad doctor``
answers and ``cad inspect`` reads FILE, an .xbf an engine wrote. What Publish Release asks of each platform's wheel
before anything is uploaded, and what cad wheels asks of the wheel it builds.

``compare``: REF_DIR and OUT_DIR each hold xbf/ and step/, tools/smoke.py's folders of the same documents. Each is held
by tools/compare.py, the bars the modules are held to: an .xbf's answers by the parity bar, a STEP's with --libm
(the two platforms' C maths libraries may round OCCT's STEP transfer apart in a last bit: a part's shape bytes
counted, not failed). Beside that verdict, the largest relative difference of any number two answers hold at the same
place (the structure's, the elements' and measures' JSON; a mesh's node positions and normals where the two
meshes hold the same triangles; every number of a STEP export where the two hold the same text between them), so
what the bars let pass is said, not only that it passed. One rule is compare.py's but for another platform: a STEP
export compare.py holds byte for byte may differ there in a number's last bits (STEP_APART). Standard library
only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools"))
sys.path.insert(0, str(HERE / "scripts"))
import sources  # noqa: E402 - scripts/sources.py, the digest a wheel carries

# What a library may need, per format: the system's C library and the libraries every installation of the system
# has. Everything else -- a C++ runtime, a compiler's runtime, a window system, OpenGL, fonts -- fails.
ALLOWED = {
    "elf": [r"libc\.so\.6", r"libm\.so\.6", r"libpthread\.so\.0", r"libdl\.so\.2", r"librt\.so\.1",
            r"ld-linux-[\w-]+\.so\.\d"],
    "macho": [r"/usr/lib/libSystem\.B\.dylib", r"/usr/lib/libc\+\+\.1\.dylib"],
    "pe": [r"kernel32\.dll", r"advapi32\.dll", r"user32\.dll", r"gdi32\.dll", r"ws2_32\.dll", r"wsock32\.dll",
           r"shell32\.dll", r"psapi\.dll", r"winmm\.dll", r"ole32\.dll", r"windowscodecs\.dll", r"msvcrt\.dll", r"api-ms-win-crt-[\w-]+\.dll",
           r"api-ms-win-core-[\w-]+\.dll", r"bcrypt\.dll"],
}
NAMES = {"elf": "libcad.so", "macho": "libcad.dylib", "pe": "libcad.dll"}
# OCCT's licence texts, and the notice that the modules use OCCT, which go wherever the modules go (licenses/).
LICENCES = ("LICENSE_LGPL_21.txt", "OCCT_LGPL_EXCEPTION.txt", "NOTICE.txt")


def run(*command: str) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def functions() -> set[str]:
    """The ABI's functions, by the header, as scripts/library.sh exports them."""
    return set(re.findall(r"\b(cad_[a-z0-9_]*)\(", (HERE / "include" / "libcad.h").read_text(encoding="utf-8")))


def deployment_target() -> str:
    found = re.search(r"^MACOS_DEPLOYMENT_TARGET=(\S+)", (HERE / "scripts" / "occt-config.sh").read_text(), re.M)
    return found[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def library(path: Path) -> dict:
    head = path.read_bytes()[:4]
    kind = "elf" if head == b"\x7fELF" else "macho" if head in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe") else \
        "pe" if head[:2] == b"MZ" else None
    if kind is None:
        raise SystemExit(f"{path}: no ELF, Mach-O or PE file")
    record = {"library": path.name, "format": kind, "bytes": path.stat().st_size, "sha256": sha256(path)}
    wrong = []
    if path.name != NAMES[kind]:
        wrong.append(f"named {path.name}, where cad._libcad loads {NAMES[kind]}")
    if kind == "elf":
        exported = {line.split()[-1].split("@")[0] for line in run("nm", "-D", "--defined-only", str(path)).splitlines()
                    if line.strip()}
        needed = re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", run("readelf", "-d", str(path)))
        glibc = re.findall(r"GLIBC_(\d+)\.(\d+)", run("readelf", "-V", str(path)))
        record["glibc"] = ".".join(map(str, max((int(a), int(b)) for a, b in glibc))) if glibc else None
        record["machine"] = re.search(r"Machine:\s+(.+)", run("readelf", "-h", str(path)))[1].strip()
    elif kind == "macho":
        exported = {line.split()[-1][1:] for line in run("nm", "-gU", str(path)).splitlines() if line.strip()}
        commands = run("otool", "-l", str(path))
        needed = re.findall(r"cmd LC_(?:LOAD|LOAD_WEAK|REEXPORT)_DYLIB\n\s+cmdsize \d+\n\s+name (\S+)", commands)
        targets = set(re.findall(r"\bminos (\S+)", commands))
        record["minos"] = sorted(targets)
        record["machine"] = run("lipo", "-archs", str(path)).strip()
        if targets != {deployment_target()}:
            wrong.append(f"built for macOS {sorted(targets)}, not {deployment_target()}")
        signed = subprocess.run(["codesign", "--verify", "--verbose", str(path)], capture_output=True, text=True)
        record["signed"] = signed.returncode == 0
        if not record["signed"]:
            wrong.append(f"not validly signed: {signed.stderr.strip()}")
    else:
        dump = run("objdump", "-p", str(path))
        # The export table's names, one a line, "[   0] cad_abi_version" (binutils prints more before the name since 2.40).
        table = dump.split("[Ordinal/Name Pointer] Table", 1)[1] if "[Ordinal/Name Pointer] Table" in dump else ""
        exported = set(re.findall(r"^\s*\[\s*\d+\].*?(\S+)$", table.split("\n\n", 1)[0], re.M))
        needed = re.findall(r"DLL Name: (\S+)", dump)
        record["machine"] = re.search(r"file format (\S+)", run("objdump", "-f", str(path)))[1]
    expected = functions()
    record["exports"] = len(exported)
    record["dependencies"] = needed
    if exported != expected:
        wrong.append(f"exports {sorted(exported - expected)[:8]} besides the ABI's, lacks {sorted(expected - exported)}")
    unexpected = [name for name in needed if not any(re.fullmatch(p, name, re.I) for p in ALLOWED[kind])]
    if unexpected:
        wrong.append(f"needs {unexpected}, which a stock system may lack")
    record["ok"] = not wrong
    record["wrong"] = wrong
    return record


def wheel(path: Path, built: dict | None) -> dict:
    version = (HERE.parents[1] / "VERSION").read_text().strip()
    found = re.fullmatch(r"cad-([^-]+)-py3-none-([\w.]+)\.whl", path.name)
    record = {"wheel": path.name, "bytes": path.stat().st_size, "sha256": sha256(path), "library": built}
    wrong = []
    if not found or found[1] != version:
        wrong.append(f"named {path.name}: not cad {version}'s py3-none wheel")
    tag = found[2] if found else ""
    record["tag"] = tag
    if tag == "any":
        wrong.append("a wheel of cad for any platform carries no native library")
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        carried = [name for name in names if name in {f"cad/_libcad/{library}" for library in NAMES.values()}]
        if built is None:
            wrong.append("a platform's wheel is checked against its library's record (--library-record)")
        elif carried != [f"cad/_libcad/{built['library']}"]:
            wrong.append(f"carries {carried}, not cad/_libcad/{built['library']}")
        elif hashlib.sha256(archive.read(carried[0])).hexdigest() != built["sha256"]:
            wrong.append(f"its {carried[0]} is not the library checked")
        missing = [text for text in LICENCES if f"cad/_libcad/licenses/{text}" not in names]
        if missing:
            wrong.append(f"cad/_libcad/licenses lacks {missing}")
        if any(name.startswith("cad/_libcad/modules/") for name in names):
            wrong.append("carries cad/_libcad/modules: the page's module ships with the page's build alone (cad/_static)")
        # The digest of the core's sources it was built from (scripts/sources.py): the tree's, which built it.
        record["sources"] = archive.read("cad/_libcad/SOURCES").decode().strip() if "cad/_libcad/SOURCES" in names else None
        if record["sources"] != sources.digest():
            wrong.append(f"carries the sources' digest {record['sources']}, not this tree's {sources.digest()}")
        metadata = next((archive.read(name).decode() for name in names if name.endswith(".dist-info/METADATA")), "")
        if re.search(r"(?mi)^Requires-Dist: libcad\b", metadata):
            wrong.append("its metadata requires libcad, which no index holds: cad carries the core itself")
    if tag.startswith("manylinux_"):
        # auditwheel names the most compatible tag the wheel's symbols allow; the wheel's own must be that or newer.
        said = run("auditwheel", "show", str(path))
        allows = re.search(r'consistent\s+with\s+the\s+following\s+platform\s+tag:\s+"manylinux_(\d+)_(\d+)_(\w+)"', said)
        claims = re.fullmatch(r"manylinux_(\d+)_(\d+)_(\w+)", tag)
        record["auditwheel"] = " ".join(allows[0].split()) if allows else said.strip()[-300:]
        if not allows or not claims or allows[3] != claims[3] or \
                (int(allows[1]), int(allows[2])) > (int(claims[1]), int(claims[2])):
            wrong.append(f"auditwheel does not agree with {tag}: {record['auditwheel']}")
        if "external shared libraries are required" in said:
            wrong.append("auditwheel finds a library the wheel needs and no manylinux system has")
    record["ok"] = not wrong
    record["wrong"] = wrong
    return record


# What the installed wheel's Python is asked, with nothing of a checkout on its path (-I): the library loads.
LOADS = ("import cad._libcad as core; problem = core.unavailable(load=True); assert problem is None, problem; "
         "print('libcad', core.occt_version(), 'loads', core.library())")


def install(path: Path, document: Path) -> dict:
    """``path`` installed into a fresh environment with what it requires, and asked what a person's first commands
    ask (see the module). Each command writes where this does; the first that fails is the record's ``wrong``."""
    version = (HERE.parents[1] / "VERSION").read_text().strip()
    path, document = path.resolve(), document.resolve()
    record = {"wheel": path.name, "document": document.name}
    wrong = []
    # Beside the runner's other temporary folders where there is one: a short path, which a socket's name needs.
    work = Path(tempfile.mkdtemp(prefix="cw-", dir=os.environ.get("RUNNER_TEMP") or None))
    try:
        environ = {**os.environ, "CAD_STATE_DIR": str(work / "state"), "CAD_CACHE_DIR": str(work / "cache"),
                   "CAD_RUNTIME_DIR": str(work / "engine"), "CAD_UPDATE_CHECK": "0", "DO_NOT_TRACK": "1"}
        subprocess.run([sys.executable, "-m", "venv", str(work / "venv")], check=True)
        folder = work / "venv" / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        python, cad = str(folder / f"python{suffix}"), str(folder / f"cad{suffix}")
        commands = [
            [python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", str(path)],
            [cad, "--version"],
            [python, "-I", "-c", LOADS],
            [cad, "doctor"],
            [cad, "inspect", str(document)],
        ]
        for command in commands:
            shown = " ".join(["cad" if word == cad else "python" if word == python else word for word in command[:3]])
            print(f"$ {shown}{' ...' if len(command) > 3 else ''}", flush=True)
            # `cad --version` is read, for its last line; every other command writes where this does.
            reads = command[1:] == ["--version"]
            done = subprocess.run(command, cwd=work, env=environ, stdout=subprocess.PIPE if reads else None,
                                  text=True, encoding="utf-8", errors="replace")
            if reads:
                print(done.stdout, end="", flush=True)
                lines = done.stdout.strip().splitlines()
                if done.returncode == 0 and (not lines or lines[-1] != f"cad {version}"):
                    wrong.append(f"`cad --version` ends with {lines[-1] if lines else 'nothing'!r}, not 'cad {version}'")
            if done.returncode != 0:
                wrong.append(f"`{shown}` ended with exit status {done.returncode}")
            if wrong:
                break
    finally:
        shutil.rmtree(work, ignore_errors=True)
    record["ok"] = not wrong
    record["wrong"] = wrong
    return record


# A STEP export written on another platform: the same text, every number within STEP_APART of the reference's,
# relative to the larger of the two and 1 (a length in mm, a direction's component), as compare.py holds a
# structure's numbers. The C maths libraries round OCCT's STEP writer apart in a last bit now and then (measured: a
# coordinate of about 1e-14 mm, 8.9e-16 apart); compare.py holds the modules' STEP byte for byte, their maths being
# the same everywhere.
STEP_APART = 1e-12
NUMBER = rb"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?"


def step_apart(a: bytes, b: bytes) -> float | None:
    """How far apart two STEP files' numbers are (STEP_APART's measure), or None where their text differs."""
    if re.split(NUMBER, a) != re.split(NUMBER, b):
        return None
    pairs = zip(re.findall(NUMBER, a), re.findall(NUMBER, b))
    return max((abs(float(x) - float(y)) / max(abs(float(x)), abs(float(y)), 1.0) for x, y in pairs if x != y),
               default=0.0)


class Spread:
    """The largest difference of numbers held at the same place, and where: relative to the larger of the two and 1
    (a JSON number, a STEP's), or to the part's size (a mesh's coordinate), since near zero a number's own magnitude
    says nothing of how far apart two are."""

    def __init__(self):
        self.largest, self.where, self.numbers = 0.0, "", 0

    def add(self, a: float, b: float, where: str, scale: float = 0.0) -> None:
        self.numbers += 1
        if a == b:
            return
        if math.isnan(a) or math.isnan(b) or math.isinf(a) or math.isinf(b):
            relative = math.inf
        else:
            relative = abs(a - b) / max(abs(a), abs(b), scale)
        if relative > self.largest:
            self.largest, self.where = relative, where

    def json(self, a, b, where: str) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for key in a.keys() & b.keys():
                self.json(a[key], b[key], f"{where}/{key}")
        elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            for i, (x, y) in enumerate(zip(a, b)):
                self.json(x, y, f"{where}[{i}]")
        elif type(a) in (int, float) and type(b) in (int, float) and (type(a) is float or type(b) is float):
            self.add(float(a), float(b), where, 1.0)

    def mesh(self, a: bytes, b: bytes, where: str) -> None:
        import compare

        one, other = compare.mesh(a), compare.mesh(b)
        if one["counts"] != other["counts"] or one["indices"] != other["indices"] or one["faces"] != other["faces"]:
            return  # another triangulation: compare.py's bars hold it, face by face; no number pairs with another
        extent = max((abs(v) for v in one["positions"]), default=0.0)
        for name, scale in (("positions", extent), ("normals", 1.0), ("points", extent), ("vertices", extent)):
            for i, (p, q) in enumerate(zip(one[name], other[name])):
                self.add(p, q, f"{where} {name} {i}", scale)

    def text(self, a: bytes, b: bytes, where: str) -> bool:
        """A STEP's numbers, where the two files are the same text between them; False where they are not."""
        if re.split(NUMBER, a) != re.split(NUMBER, b):
            return False
        for i, (x, y) in enumerate(zip(re.findall(NUMBER, a), re.findall(NUMBER, b))):
            self.add(float(x), float(y), f"{where} number {i}", 1.0)
        return True


def spread(ref: Path, out: Path) -> Spread:
    found = Spread()
    for model in sorted(p for p in ref.iterdir() if (p / "structure.json").is_file()):
        other = out / model.name
        name = f"{ref.name}/{model.name}"
        found.json(json.loads((model / "structure.json").read_bytes()), json.loads((other / "structure.json").read_bytes()),
                   f"{name} structure")
        for part in sorted((model / "parts").iterdir(), key=lambda p: int(p.name)):
            for file in ("elements.json", "measure.json"):
                found.json(json.loads((part / file).read_bytes()), json.loads((other / "parts" / part.name / file).read_bytes()),
                           f"{name} part {part.name} {file}")
            found.mesh((part / "mesh.xbm").read_bytes(), (other / "parts" / part.name / "mesh.xbm").read_bytes(),
                       f"{name} part {part.name} mesh")
        step = model / "exports" / "step"
        if step.is_file() and (other / "exports" / "step").is_file():
            found.text(step.read_bytes(), (other / "exports" / "step").read_bytes(), f"{name} STEP export")
    return found


def compare_answers(ref: Path, out: Path) -> dict:
    import compare

    record = {"models": 0, "failing": [], "shape_bytes_apart": 0, "other_triangles": 0, "exports_same_shape": 0,
              "step_exports_apart": 0, "step_export_largest": 0.0}
    for kind, libm in (("xbf", False), ("step", True)):
        for model in sorted(p.name for p in (ref / kind).iterdir() if (p / "structure.json").is_file()):
            if not (out / kind / model / "structure.json").is_file():
                record["failing"].append({"model": f"{kind}/{model}", "missing": True})
                continue
            report = compare.compare(ref / kind / model, out / kind / model, libm=libm)
            exports = report.get("exports", {})
            if exports.get("step") == "differ":
                apart = step_apart((ref / kind / model / "exports" / "step").read_bytes(),
                                   (out / kind / model / "exports" / "step").read_bytes())
                if apart is not None and apart <= STEP_APART:
                    exports["step"] = "numbers apart within STEP_APART"
                    record["step_exports_apart"] += 1
                    record["step_export_largest"] = max(record["step_export_largest"], apart)
                    # compare.py's verdict, with the STEP export so held.
                    report["ok"] = (report["structure"] == "ok" and (libm or report["shape_bytes"] == "identical")
                                    and not report["mesh"]["failing"] and report["elements"] == "ok"
                                    and report["measure"] == "ok" and all(v != "differ" for v in exports.values()))
            record["models"] += 1
            record["shape_bytes_apart"] += report.get("shape_bytes_apart", 0)
            record["other_triangles"] += report["mesh"]["other_triangles"]
            record["exports_same_shape"] += sum(v == "same shape" for v in report.get("exports", {}).values())
            if not report["ok"]:
                record["failing"].append({**report, "model": f"{kind}/{model}"})
    spreads = [spread(ref / kind, out / kind) for kind in ("xbf", "step")]
    worst = max(spreads, key=lambda s: s.largest)
    record["largest_relative"] = worst.largest
    record["largest_where"] = worst.where
    record["numbers"] = sum(s.numbers for s in spreads)
    record["ok"] = not record["failing"]
    return record


def size(n: int) -> str:
    return f"{n / 1e6:.1f} MB"


def summary(folder: Path, reference: str) -> str:
    """One row a wheel: FOLDER/<target>/wheel.json (the wheel's record, its library's inside) and, for each target
    but the reference, compare.json."""
    rows = [f"| Target | Wheel | Size | Library | Exports | Needs | Against {reference} |", "|---|---|---|---|---|---|---|"]
    for path in sorted(folder.glob("*/wheel.json")):
        target = path.parent.name.removeprefix("libcad-answers-")
        built = json.loads(path.read_text())
        lib = built["library"]
        compared = path.parent / "compare.json"
        if target == reference:
            verdict = "the reference"
        elif compared.is_file():
            c = json.loads(compared.read_text())
            verdict = (f"{'within the bars' if c['ok'] else 'FAILS: ' + ', '.join(f['model'] for f in c['failing'])} "
                       f"({c['models']} documents); largest relative difference {c['largest_relative']:.2g}"
                       f"{' at ' + c['largest_where'] if c['largest_where'] else ''}; {c['shape_bytes_apart']} STEP "
                       f"parts' shape bytes apart, {c['other_triangles']} meshes triangulated otherwise, "
                       f"{c['exports_same_shape']} exports the same shape in other bytes, {c['step_exports_apart']} STEP exports "
                       f"numbers apart by {c['step_export_largest']:.2g} at most")
        else:
            verdict = "not compared"
        detail = f", glibc {lib['glibc']}" if lib.get("glibc") else f", macOS {', '.join(lib['minos'])}" if lib.get("minos") else ""
        rows.append(f"| {target} | `{built['wheel']}` | {size(built['bytes'])} | {size(lib['bytes'])} ({lib['machine']}{detail}) "
                    f"| {lib['exports']} | {', '.join(f'`{d}`' for d in lib['dependencies'])} | {verdict} |")
    return "\n".join(rows) + "\n"


def write(record: dict, to: Path | None) -> None:
    print(json.dumps(record))
    if to:
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_text(json.dumps(record, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("library")
    one.add_argument("path", type=Path)
    one.add_argument("--record", type=Path)
    one = commands.add_parser("wheel")
    one.add_argument("path", type=Path)
    one.add_argument("--library-record", type=Path, help="a platform's wheel: its library's record (library --record)")
    one.add_argument("--record", type=Path)
    one = commands.add_parser("install")
    one.add_argument("path", type=Path)
    one.add_argument("--document", type=Path, required=True, help="an .xbf an engine wrote, which the installed cad reads")
    one = commands.add_parser("compare")
    one.add_argument("ref", type=Path)
    one.add_argument("out", type=Path)
    one.add_argument("--record", type=Path)
    one = commands.add_parser("summary")
    one.add_argument("folder", type=Path)
    one.add_argument("--reference", required=True, help="the target the others are compared with")
    args = parser.parse_args()
    if args.command == "library":
        record = library(args.path)
    elif args.command == "wheel":
        record = wheel(args.path, json.loads(args.library_record.read_text()) if args.library_record else None)
    elif args.command == "install":
        record = install(args.path, args.document)
    elif args.command == "compare":
        record = compare_answers(args.ref, args.out)
    else:
        sys.stdout.write(summary(args.folder, args.reference))
        return 0
    write(record, getattr(args, "record", None))
    for line in record.get("wrong", []):
        print(f"{args.path}: {line}", file=sys.stderr)
    for failing in record.get("failing", []):
        print(f"differs from the reference: {json.dumps(failing)[:2000]}", file=sys.stderr)
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
